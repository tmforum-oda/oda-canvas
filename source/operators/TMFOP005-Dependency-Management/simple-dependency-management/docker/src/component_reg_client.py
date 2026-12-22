"""
ComponentRegistryClient

A helper class to communicate with a ComponentRegistry endpoint.
"""

import sys
import requests
from typing import List, Dict, Any, Optional
from urllib.parse import parse_qs

from oauth2_requests import auth_requests


class ComponentRegistryClient:
    """
    Helper class to communicate with a ComponentRegistry endpoint.

    By default a registry that can't be reached looks like an empty one. With strict=True the
    error is raised, for a caller that must tell the two apart.
    """

    def __init__(self, base_url: str, strict: bool = False):
        self.base_url = base_url.rstrip("/")
        self.strict = strict

    def find_exposed_apis(self, oas_specification: str) -> List[Dict[str, Any]]:
        """
        Query the ComponentRegistry for ExposedAPIs matching the oas_specification.
        Returns a list of matching ExposedAPIs (with their parent Component info).
        """
        try:
            filter_str = f"$[?(@.resourceCharacteristic[?(@.name=='specification' && @.value.url=='{oas_specification}')])]"
            url = f"{self.base_url}/resource"
            response = auth_requests.get(url, params={"filter": filter_str}, timeout=10)
            response.raise_for_status()
            return response.json()  # List of Components, each with filtered ExposedAPIs
        except Exception as e:
            print(f"Error querying {self.base_url}: {e}", file=sys.stderr)
            if self.strict:
                raise
            return []

    def get_upstream_registries(self) -> List[str]:
        """
        Query the ComponentRegistry for its upstream registries.
        Returns a list of upstream registry URLs.
        """
        return list(self.get_upstream_sources())

    def get_upstream_sources(self) -> Dict[str, Optional[str]]:
        """
        Query the ComponentRegistry for its upstream registries.
        Returns a dict of upstream registry URL -> source name. An upstream registry stores
        the resources of this registry with "<source name>:" in place of the "self:" id prefix.
        The source name is None if the subscription has none, then the ids stay unchanged.
        """
        try:
            url = f"{self.base_url}/hub"
            response = auth_requests.get(url, timeout=10)
            response.raise_for_status()
            registries = response.json()  # List of ComponentRegistry objects
            sources = {}
            for reg in registries:
                if "callback" in reg:
                    query = parse_qs(reg.get("query") or "")
                    upstream_url = reg["callback"].replace("/sync", "")
                    sources[upstream_url] = query.get("source", [None])[0]
            return sources
        except Exception as e:
            print(
                f"Error fetching upstream registries from {self.base_url}: {e}",
                file=sys.stderr,
            )
            if self.strict:
                raise
            return {}
