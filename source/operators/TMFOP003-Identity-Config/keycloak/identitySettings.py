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


def identity_settings(client_id: str, base_url: str, realm: str, public_issuers: str = "") -> dict:
    """
    The settings for a client in Keycloak.

    Args:
        client_id: the client of the component
        base_url: the address where components reach Keycloak
        realm: the Keycloak realm
        public_issuers: the issuers of tokens that callers fetch at other addresses, separated with commas

    Returns the content of the ConfigMap
    """
    internal = f"{base_url.rstrip('/')}/realms/{realm}"
    # Keycloak names the address where a token was fetched as its issuer. Behind Istio it can leave
    # out the port, and then the addresses in its discovery document do not work in the cluster.
    # Therefore the ConfigMap has the addresses themselves, and both forms of the issuer.
    without_port = re.sub(r"^(https?://[^/:]+):\d+", r"\1", internal)
    issuers = [issuer.strip() for issuer in (public_issuers or "").split(",")] + [internal, without_port]
    return {
        "issuer": ",".join(dict.fromkeys(issuer for issuer in issuers if issuer)),
        "jwks_uri": f"{internal}/protocol/openid-connect/certs",
        "token_endpoint": f"{internal}/protocol/openid-connect/token",
        "client_id": client_id,
        "audience": client_id,
        "roles_claim": "resource_access.{clientId}.roles",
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
