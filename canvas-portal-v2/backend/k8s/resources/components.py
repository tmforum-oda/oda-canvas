from kubernetes import client
from auth.models import AuthUser
from k8s.impersonation import get_impersonated_client

ODA_GROUP = "oda.tmforum.org"
ODA_VERSION = "v1"
COMPONENTS_PLURAL = "components"


def split_api_versions(api: dict) -> list[dict]:
    """Return one flat API per version held in a v1 `specification` list.

    In v1 the path, port, implementation and other fields of an API are either in
    its root or in each `specification` entry, so one API can have several versions.
    The fields of an entry win over those in the root. `specification` becomes the
    url as text. The urls of entries that hold nothing else are added to the first version.
    """
    entries = [entry for entry in api.get("specification") or [] if isinstance(entry, dict)]
    versions = [entry for entry in entries if entry.get("implementation") or entry.get("path")]
    other_urls = [entry["url"] for entry in entries if entry not in versions and entry.get("url")]

    result = []
    for index, version in enumerate(versions or [{}]):
        urls = [version["url"]] if version.get("url") else []
        if index == 0:
            urls += other_urls
        result.append({**api, **version, "specification": ", ".join(urls)})
    return result


def list_components(user: AuthUser) -> list[dict]:
    api_client = get_impersonated_client(user)
    custom_api = client.CustomObjectsApi(api_client)
    response = custom_api.list_cluster_custom_object(group=ODA_GROUP, version=ODA_VERSION, plural=COMPONENTS_PLURAL)
    return response.get("items", [])


def get_component(name: str, namespace: str, user: AuthUser) -> dict:
    api_client = get_impersonated_client(user)
    custom_api = client.CustomObjectsApi(api_client)
    return custom_api.get_namespaced_custom_object(group=ODA_GROUP, version=ODA_VERSION, namespace=namespace, plural=COMPONENTS_PLURAL, name=name)


def list_components_in_namespace(namespace: str, user: AuthUser) -> list[dict]:
    api_client = get_impersonated_client(user)
    custom_api = client.CustomObjectsApi(api_client)
    response = custom_api.list_namespaced_custom_object(group=ODA_GROUP, version=ODA_VERSION, namespace=namespace, plural=COMPONENTS_PLURAL)
    return response.get("items", [])
