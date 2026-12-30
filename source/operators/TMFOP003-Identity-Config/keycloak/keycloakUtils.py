import requests

# Marks a client that people sign in with, as <namespace>/<name> of its IdentityConfig
OWNER_ATTRIBUTE = "oda.tmforum.org/identityconfig"
# The same mark from the ExposedUI operator, which made these clients itself before version 0.4
EARLIER_OWNER_ATTRIBUTE = "oda.tmforum.org/exposedui"


class NotOurClient(Exception):
    """A client with this name exists, and it was not made for this IdentityConfig"""


def is_owner(client: dict, owner: str) -> bool:
    """Whether a client that people sign in with was made for this IdentityConfig"""
    attributes = client.get("attributes") or {}
    return owner in (attributes.get(OWNER_ATTRIBUTE), attributes.get(EARLIER_OWNER_ATTRIBUTE))


class Keycloak:

    def __init__(self, url):
        self._url = url

    def get_token(self, user: str, pwd: str) -> str:
        """
        Takes the admin username and password and returns a session
        token for future Bearer authentication

        Returns the token, or raises an exception for the caller to
        catch
        """
        try:
            r = requests.post(
                self._url + "/realms/master/protocol/openid-connect/token",
                data={
                    "username": user,
                    "password": pwd,
                    "grant_type": "password",
                    "client_id": "admin-cli",
                },
            )
            r.raise_for_status()
            return r.json()["access_token"]
        except requests.HTTPError as e:
            raise RuntimeError(
                f"get_token failed with HTTP status {r.status_code}: {e}"
            ) from None

    def create_client(self, client: str, url: str, token: str, realm: str, owner: str = None) -> None:
        """
        POSTs a new client named according to the componentName for
        a new component. The client of an owner is marked as theirs

        Returns nothing, or raises an exception for the caller to catch
        """
        if url == "":
            json_obj = {"clientId": client, "serviceAccountsEnabled": True}
        else:
            json_obj = {"clientId": client, "rootUrl": url, "serviceAccountsEnabled": True}
        if owner:
            json_obj.update(serviceAccountsEnabled=False, attributes={OWNER_ATTRIBUTE: owner})

        try:  # to create the client in Keycloak
            r = requests.post(
                self._url + "/admin/realms/" + realm + "/clients",
                json=json_obj,
                headers={"Authorization": "Bearer " + token},
            )
            r.raise_for_status()
        except requests.HTTPError as e:
            # ! This might hide actual errors
            # ! The keycloak API isn't idempotent.
            # ! If a client exists it returns 409 instead of 201
            # ! But why did we call create_client for a client that
            # ! exists?
            if r.status_code == 409:
                pass  # because the client exists, which is what we want
            else:
                raise RuntimeError(
                    "create_client failed with HTTP status " f"{r.status_code}: {e}"
                ) from None

    def set_sign_in(self, client_id: str, sign_in: dict, owner: str, token: str, realm: str) -> None:
        """
        Makes an existing client one that people sign in with, and only that: it has no service
        account, and does not exchange passwords for tokens

        Args:
            client_id: the id that Keycloak gave the client, from get_client_list
            sign_in: spec.signIn of the IdentityConfig
            owner: <namespace>/<name> of the IdentityConfig

        Returns nothing, or raises an exception for the caller to catch. It is a NotOurClient if
        the client belongs to something else: that must not change
        """
        address = self._url + "/admin/realms/" + realm + "/clients/" + client_id
        headers = {"Authorization": "Bearer " + token}
        try:
            r = requests.get(address, headers=headers)
            r.raise_for_status()
            client = r.json()
            if not is_owner(client, owner):
                raise NotOurClient(f"Client {client['clientId']} was not made for {owner}")
            client.update(
                publicClient=False,
                standardFlowEnabled=True,
                implicitFlowEnabled=False,
                directAccessGrantsEnabled=False,
                serviceAccountsEnabled=False,
                redirectUris=sign_in["redirectUris"],
                webOrigins=[],
                attributes={
                    **(client.get("attributes") or {}),
                    OWNER_ATTRIBUTE: owner,
                    "pkce.code.challenge.method": "S256",
                    # Keycloak keeps this list in one string
                    "post.logout.redirect.uris": "##".join(sign_in.get("postLogoutRedirectUris") or []),
                },
            )
            r = requests.put(address, json=client, headers=headers)
            r.raise_for_status()
        except requests.HTTPError as e:
            raise RuntimeError(
                f"set_sign_in failed with HTTP status {r.status_code}: {e}"
            ) from None

    def del_client(self, client: str, token: str, realm: str, owner: str = None) -> None:
        """
        DELETEs a client. If an owner is given, a client that is not theirs stays

        Returns nothing, or raises an exception for the caller to catch
        """

        try:  # to GET the id of the existing client that we need to DELETE it
            r_a = requests.get(
                self._url + "/admin/realms/" + realm + "/clients",
                params={"clientId": client},
                headers={"Authorization": "Bearer " + token},
            )
            r_a.raise_for_status()
        except requests.HTTPError as e:
            raise RuntimeError(
                "del_client failed to get client ID with HTTP status "
                f"{r_a.status_code}: {e}"
            ) from None

        if len(r_a.json()) > 0 and owner and not is_owner(r_a.json()[0], owner):
            return

        if len(r_a.json()) > 0:  # we found a client with a matching name
            target_client_id = r_a.json()[0]["id"]

            try:  # to delete the client matching the id we found
                r_b = requests.delete(
                    self._url
                    + "/admin/realms/"
                    + realm
                    + "/clients/"
                    + target_client_id,
                    headers={"Authorization": "Bearer " + token},
                )
                r_b.raise_for_status()
            except requests.HTTPError as e:
                raise RuntimeError(
                    "del_client failed to delete client with HTTP status "
                    f"{r_b.status_code}: {e}"
                ) from None

        else:  # we didn't find a client with a matching name
            # ! This might hide actual errors
            # ! If the client doesn't exist the API call returns an
            # ! empty JSON array, but why did we call del_client for a
            # ! client that didn't exist?
            pass  # because the client doesn't exist, which is OK

    def get_client_list(self, token: str, realm: str) -> dict:
        """
        GETs a list of clients in the realm to ensure there is a
        client to match the componentName

        Returns a dictonary of clients and ids or raises
        an exception for the caller to catch
        """
        try:
            r = requests.get(
                self._url + "/admin/realms/" + realm + "/clients",
                headers={"Authorization": "Bearer " + token},
            )
            r.raise_for_status()
            client_list = dict((d["clientId"], d["id"]) for d in r.json())
            return client_list
        except requests.HTTPError as e:
            raise RuntimeError(
                "get_client_list failed with HTTP status " f"{r.status_code}: {e}"
            ) from None

    def add_role(self, role: str, client_id: str, token: str, realm: str, description: str = None) -> None:
        """
        POST new roles to the right client in the right realm in
        Keycloak

        Returns nothing or raises an exception for the caller to catch
        """

        # Build the JSON payload with role name and optional description
        role_data = {"name": role}
        if description is not None:
            role_data["description"] = description

        try:  # to add new role to Keycloak
            r = requests.post(
                self._url
                + "/admin/realms/"
                + realm
                + "/clients/"
                + client_id
                + "/roles",
                json=role_data,
                headers={"Authorization": "Bearer " + token},
            )
            r.raise_for_status()
        except requests.HTTPError as e:
            if r.status_code == 409:
                pass  # because the role already exists, which is acceptable but suspicious
            else:
                raise RuntimeError(
                    "add_role failed with HTTP status " f"{r.status_code}: {e}"
                ) from None

    def del_role(self, role: str, client: str, token: str, realm: str) -> None:
        """
        DELETE removed roles from the right client in the right realm
        in Keycloak

        Returns nothing or raises an exception for the caller to catch
        """

        try:  # to remove role from Keycloak
            r = requests.delete(
                self._url
                + "/admin/realms/"
                + realm
                + "/clients/"
                + client
                + "/roles/"
                + role,
                headers={"Authorization": "Bearer " + token},
            )
            r.raise_for_status()
        except requests.HTTPError as e:
            if r.status_code == 404:
                pass  # because the role does not exist which is acceptable but suspicious
            else:
                raise RuntimeError(
                    "del_role failed with HTTP status " f"{r.status_code}: {e}"
                ) from None