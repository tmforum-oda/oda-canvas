# TMFOP003 Identity Config Operators

Ensures every ODA Component's roles and permissions are correctly registered in the enterprise Identity Management system. It eliminates manual access control provisioning by automatically translating each component's declared security requirements into the appropriate roles, so that the right people and systems have the right access — consistently and at scale. Multiple identity provider implementations are supported.

---

Each ODA Component includes a declarative definition of its requirements for creating Roles and Permissions in the Identity Management system. 

A Canvas platform can use any Identity Management system. IdentityConfig Operators automate the configuration of whatever Identity Management service is used.

The Component Operator takes the `Component` custom resource and extracts the identity configuration requirements into an IdentityConfig resource. The IdentityConfig Operator is a class of Canvas Operator that then manages the lifecycle of these `IdentityConfig` resources. In a given Canvas implementation, you can implement any Identity Management system by installing the corresponding IdentityConfig operator as part of the Canvas installation.  

At present, there are IdentityConfig Operators for the following:

* [Keycloak](./keycloak/README.md): Operator for the Keycloak open source Identity Management system (https://www.keycloak.org/).
* [Microsoft Azure Entra ID](../../../installation/azure/README.md): Operator for Azure Entra ID (https://learn.microsoft.com/en-us/entra/identity/).

## IdentityConfig Data Model

The `IdentityConfig` resource describes the permissions a component would like to configure in the Identity Management system. The component can provide static definitions in the component itself, or the component can dynamically manage the permissions by exposing a TM Forum Open-API.


IdentityConfig with statically defined roles.

```yaml
apiVersion: oda.tmforum.org/v1
kind: IdentityConfig
metadata:
  name: ctk-productcatalogmanagementproductcatalogmanagement # Kubernetes resource name for the instance of the IdentityConfig
spec:
  canvasSystemRole: CanvasRole
  componentRole:
  - description: Product Catalogue Administrator
    name: pcadmin
  - description: Catalogue Owner for catalogue 1
    name: cat1owner
  - description: Catalogue Owner for catalogue 2
    name: cat2owner
```

IdentityConfig with dynamically defined roles. At present, this uses the TMF672 User Roles and Permissions API, while support for the TMF669 Party Role Management API will be deprecated in the future.

```yaml
apiVersion: oda.tmforum.org/v1
kind: IdentityConfig
metadata:
  name: ctk-productcatalogmanagementproductcatalogmanagement # Kubernetes resource name for the instance of the IdentityConfig
spec:
  canvasSystemRole: CanvasRole
  permissionSpecificationSetAPI:
    implementation: ctk-permissionspecapi
    path: /ctk-productcatalogmanagement/rolesAndPermissionsManagement/v5
    port: 8080
```

```yaml
apiVersion: oda.tmforum.org/v1
kind: IdentityConfig
metadata:
  name: ctk-productcatalogmanagementproductcatalogmanagement # Kubernetes resource name for the instance of the IdentityConfig
spec:
  canvasSystemRole: CanvasRole
  partyRoleAPI:
    implementation: ctk-partyroleapi
    path: /ctk-productcatalogmanagement/tmf-api/partyRoleManagement/v4
    port: 8080
```

## Identity settings for the component

When the operator has created the client of a component, it writes a ConfigMap `<component>-identity` in the component's namespace. It tells the component how to use the identity platform, so that the component needs no configuration that is specific to one. The credentials of the client are in the Secret `<component>-secret`, which the [Credentials Management](../TMFOP004-Credentials-Management/README.md) operator creates. Kubernetes removes the ConfigMap together with the `IdentityConfig`.

| Key | Value | With Keycloak | With Microsoft Entra ID |
|---|---|---|---|
| `issuer` | Accepted `iss` claims of access tokens, separated with commas | `https://<host>/realms/odari` | `https://login.microsoftonline.com/<tenant id>/v2.0` |
| `discovery_url` | Optional. The OpenID Connect discovery document, if it is not at `<issuer>/.well-known/openid-configuration` | | |
| `jwks_uri` | Optional. Where the public keys are, if the discovery document gives no address that works in the cluster | in-cluster address | |
| `token_endpoint` | Optional. Where to get tokens, in the same case | in-cluster address | |
| `audience` | The value that the `aud` claim must contain | `<component>` | `<application id>` |
| `roles_claim` | The claim with the roles of the caller. Dots lead into nested claims | `resource_access.<component>.roles` | `roles` |
| `scope` | Optional. The scope to ask for to call this component, if the platform needs one | | `api://<application id>/.default` |

If the `IdentityConfig` has `signIn`, the ConfigMap also has these, for a user interface that sends people to the identity platform:

| Key | Value | With Keycloak | With Microsoft Entra ID |
|---|---|---|---|
| `sign_in_issuer` | Optional. The `iss` claim of the tokens that people get. The default is the issuer in the discovery document | `https://<host>/realms/odari` | |
| `authorization_endpoint` | Optional. Where to send the browser to sign in, if the discovery document gives no address that works | public address | |
| `end_session_endpoint` | Optional. Where to send the browser to sign out, in the same case | public address | |

A component mounts the ConfigMap as an **optional** volume and reads it when it needs it, because the operator creates it after the pods have started. Only the Keycloak operator writes it at present.

The operator needs these settings for this. They are the same for an operator for any OpenID Connect provider:

| Helm value | Environment variable | What it is |
|---|---|---|
| `identityprovider.issuer` | `IDENTITY_PROVIDER_ISSUER` | The issuer URL of the identity provider, at the address where components reach it. The default is the identity provider that the Canvas installs. The Keycloak operator also takes the realm from it |
| `identityprovider.additionalissuers` | `IDENTITY_PROVIDER_ADDITIONAL_ISSUERS` | Other values that components accept in the `iss` claim, for tokens that callers fetch at another address, such as a public host name |
| `identityprovider.signinissuer` | `IDENTITY_PROVIDER_SIGN_IN_ISSUER` | The issuer URL at the address where people's browsers reach the identity provider. The default is `identityprovider.issuer` |

## Clients that people sign in with

An `IdentityConfig` can ask for a client for a user interface, with `signIn` instead of `canvasSystemRole`. The operator then registers a client for the authorization code flow with PKCE, which accepts only the given addresses. It has no service account, so its credentials can't be used to call other components.

```yaml
apiVersion: oda.tmforum.org/v1
kind: IdentityConfig
metadata:
  name: r1-productcatalogui
  labels:
    oda.tmforum.org/componentName: r1-productcatalogui
spec:
  signIn:
    redirectUris:
    - https://canvas.example.com/r1-productcatalogui/ui/auth/callback
    postLogoutRedirectUris:
    - https://canvas.example.com/r1-productcatalogui/ui/
```

## Sequence Diagrams

See [UC005-Configure-Clients-and-Roles](../../../usecase-library/UC005-Configure-Clients-and-Roles.md) for details of the Identity Management System use case.