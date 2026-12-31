"""
Tells a component how to use the identity platform, so that the component needs no configuration
that is specific to Keycloak. The settings go in a ConfigMap next to the component. An operator for
another identity platform writes the same keys with its own values: see ../README.md.
"""

import re

import kopf
import kubernetes.client
from kubernetes.client.rest import ApiException

HTTP_CONFLICT = 409


def configmap_name(client_id: str) -> str:
    """The Credentials Management operator names the Secret with the credentials <client id>-secret."""
    return client_id + "-identity"


def identity_settings(client_id: str, issuer: str, additional_issuers: str = "") -> dict:
    """
    The settings for a client in Keycloak.

    Args:
        client_id: the client of the component
        issuer: the issuer URL at the address where components reach the identity provider
        additional_issuers: the issuers of tokens that callers fetch at other addresses, separated with commas

    Returns the content of the ConfigMap
    """
    issuer = issuer.rstrip("/")
    # Keycloak names the address where a token was fetched as its issuer. Behind Istio it can leave
    # out the port, and then the addresses in its discovery document do not work in the cluster.
    # Therefore the ConfigMap has the addresses themselves, and both forms of the issuer.
    without_port = re.sub(r"^(https?://[^/:]+):\d+", r"\1", issuer)
    issuers = [other.strip() for other in (additional_issuers or "").split(",")] + [issuer, without_port]
    return {
        "issuer": ",".join(dict.fromkeys(accepted for accepted in issuers if accepted)),
        "jwks_uri": f"{issuer}/protocol/openid-connect/certs",
        "token_endpoint": f"{issuer}/protocol/openid-connect/token",
        "audience": client_id,
        "roles_claim": f"resource_access.{client_id}.roles",
    }


def sign_in_settings(issuer: str) -> dict:
    """
    What an interface needs on top of the identity settings, to send people's browsers to Keycloak.

    Args:
        issuer: the issuer URL at the address where browsers reach the identity provider

    Returns more content for the ConfigMap
    """
    issuer = issuer.rstrip("/")
    return {
        "sign_in_issuer": issuer,
        "authorization_endpoint": f"{issuer}/protocol/openid-connect/auth",
        "end_session_endpoint": f"{issuer}/protocol/openid-connect/logout",
    }


def write_configmap(owner: dict, namespace: str, client_id: str, settings: dict) -> None:
    """
    Creates or updates the ConfigMap. It belongs to the IdentityConfig, so Kubernetes removes it
    together with the component.

    Args:
        owner: the IdentityConfig resource
        namespace: the namespace of the component
        client_id: the client of the component
        settings: the content, from identity_settings

    Returns nothing, or raises a RuntimeError for the caller to catch
    """
    configmap = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": configmap_name(client_id), "namespace": namespace},
        "data": settings,
    }
    kopf.adopt(configmap, owner=owner)
    api = kubernetes.client.CoreV1Api()
    try:
        try:
            api.create_namespaced_config_map(namespace=namespace, body=configmap)
        except ApiException as e:
            if e.status != HTTP_CONFLICT:
                raise
            api.replace_namespaced_config_map(
                name=configmap_name(client_id), namespace=namespace, body=configmap
            )
    except ApiException as e:
        raise RuntimeError(f"writing ConfigMap {configmap_name(client_id)} failed: {e.status} {e.reason}") from e
