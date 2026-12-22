// Pure functions for turning ODA Component custom resources into the text
// displayed by the Component Viewer. Kept free of any Kubernetes dependencies
// so they can be unit tested in isolation.

import colors from 'colors';

export const DEFAULT_NAMESPACE = 'components';

// Description shown for each deployment_status set by the component operator.
// 'Starting' is used when the operator has not written a status yet.
export const DEPLOYMENT_STATUS_DESCRIPTIONS = {
    'Starting': 'Component controller not started processing yet',
    'In-Progress-CompCon': 'Component controller configuring APIs',
    'In-Progress-IDConfOp': 'Component controller configuring Identity Management',
    'In-Progress-SecretMan': 'Component controller configuring Secrets Management',
    'In-Progress-DepApi': 'Component controller configuring Dependent APIs',
    'Deleting': 'Component controller deleting the component\'s sub-resources',
};

export const COMPONENT_NAME_LABEL = 'oda.tmforum.org/componentName';

// The Component segments, in display order. Each ExposedAPI names its segment in spec.segment.
const SEGMENTS = ['coreFunction', 'managementFunction', 'securityFunction'];

const TROUBLESHOOTING = colors.grey('Troubleshooting: ');

/**
 * Parse the command-line arguments and environment.
 *
 * @param {string[]} argv the arguments after the script name
 * @param {object} env the process environment
 * @returns {{namespace: string, help: boolean, error?: string}}
 */
export function parseArgs(argv, env = {}) {
    const options = { namespace: env.NAMESPACE || DEFAULT_NAMESPACE, help: false };
    for (let i = 0; i < argv.length; i++) {
        const val = argv[i];
        if (val === '-n' || val === '--namespace') {
            if (!argv[i + 1]) {
                options.error = `Please provide the namespace value after ${val}`;
                return options;
            }
            options.namespace = argv[++i];
        } else if (val === '-h' || val === '--help') {
            options.help = true;
        }
    }
    return options;
}

/**
 * Pick the version of the components CRD to query: the storage version if the
 * CRD spec is available, otherwise the most recent stored version.
 *
 * @param {object} crd the components CustomResourceDefinition
 * @returns {string} the version name, e.g. 'v1'
 */
export function getCrdVersion(crd) {
    const storageVersion = crd.spec?.versions?.find((v) => v.storage);
    if (storageVersion) {
        return storageVersion.name;
    }
    const storedVersions = crd.status?.storedVersions ?? [];
    return storedVersions[storedVersions.length - 1];
}

/**
 * @param {object} component an ODA Component custom resource
 * @returns {string} its deployment status, or 'Starting' if none is set yet
 */
export function getDeploymentStatus(component) {
    return component.status?.['summary/status']?.deployment_status ?? 'Starting';
}

/**
 * @param {string} deploymentStatus a deployment status from getDeploymentStatus
 * @returns {string} the coloured 'Deployment Status' line
 */
export function formatDeploymentStatus(deploymentStatus) {
    const label = colors.gray('Deployment Status: ');
    if (deploymentStatus === 'Complete') {
        return label + colors.green(deploymentStatus);
    }
    const description = DEPLOYMENT_STATUS_DESCRIPTIONS[deploymentStatus];
    if (description) {
        return label + colors.yellow(`${deploymentStatus} : ${description}`);
    }
    return label + colors.red(`Unknown (${deploymentStatus})`);
}

/**
 * Whether a child resource (ExposedAPI, IdentityConfig, ...) belongs to a component: it has the
 * oda.tmforum.org/componentName label with the component's name, or an owner reference to it.
 *
 * @param {object} child a child custom resource
 * @param {object} component an ODA Component custom resource
 * @returns {boolean}
 */
export function belongsToComponent(child, component) {
    const labels = child.metadata?.labels ?? {};
    if (labels[COMPONENT_NAME_LABEL] === component.metadata?.name) {
        return true;
    }
    return (child.metadata?.ownerReferences ?? []).some(
        (owner) => owner.kind === 'Component' && owner.uid === component.metadata?.uid,
    );
}

/**
 * The status of an ExposedAPI, as shown by the viewer. The Component status no longer holds a
 * copy of each API's status (issue #725), so it is read from the ExposedAPI itself.
 *
 * @param {object} exposedAPI an ExposedAPI custom resource
 * @returns {{name: string, url?: string, developerUI?: string, ready: boolean}}
 */
export function apiStatus(exposedAPI) {
    return {
        name: exposedAPI.metadata?.name,
        url: exposedAPI.status?.apiStatus?.url,
        developerUI: exposedAPI.status?.apiStatus?.developerUI,
        ready: exposedAPI.status?.implementation?.ready === true,
    };
}

/**
 * Convert a list of API statuses into the tree format, keyed by API name.
 *
 * @param {object[]} apiStatuses the API statuses from apiStatus
 * @returns {object} the tree nodes for the APIs
 */
export function formatApiStatuses(apiStatuses) {
    const output = {};
    for (const status of apiStatuses ?? []) {
        const node = {
            url: status.url ? colors.blue(status.url) : colors.yellow('Not created yet'),
            ready: status.ready === true ? colors.green('true') : colors.yellow('false'),
        };
        if (status.developerUI) {
            node.developerUI = colors.blue(status.developerUI);
        }
        output[status.name] = node;
    }
    return output;
}

/**
 * @param {object} component an ODA Component custom resource
 * @param {object} children the child resources in the component's namespace
 * @returns {object[]} the statuses of the component's ExposedAPIs
 */
function componentApis(component, children) {
    return (children.exposedAPIs ?? [])
        .filter((exposedAPI) => belongsToComponent(exposedAPI, component))
        .map((exposedAPI) => ({ ...apiStatus(exposedAPI), segment: exposedAPI.spec?.segment }));
}

/**
 * @param {object} component an ODA Component custom resource
 * @param {object} children the child resources in the component's namespace
 * @returns {object|undefined} the status of the component's IdentityConfig, if present
 */
function getIdentityStatus(component, children) {
    const identityConfig = (children.identityConfigs ?? []).find(
        (child) => child.metadata?.name === component.metadata?.name && belongsToComponent(child, component),
    );
    return identityConfig?.status?.identityConfig;
}

/**
 * Build the treeify object describing the APIs and Identity Management of a
 * component, from its child ExposedAPI and IdentityConfig resources.
 *
 * @param {object} component an ODA Component custom resource
 * @param {{exposedAPIs?: object[], identityConfigs?: object[]}} children the
 *     ExposedAPIs and IdentityConfigs in the component's namespace
 * @returns {object} the tree object
 */
export function buildComponentTree(component, children = {}) {
    const tree = {};
    const apis = componentApis(component, children);

    const apiObj = {};
    for (const segment of SEGMENTS) {
        const segmentApis = apis.filter((api) => (api.segment ?? 'coreFunction') === segment);
        if (segmentApis.length > 0) {
            apiObj[colors.gray(segment)] = formatApiStatuses(segmentApis);
        }
    }
    if (Object.keys(apiObj).length > 0) {
        tree[colors.gray('APIs')] = apiObj;
    }

    const identity = getIdentityStatus(component, children);
    if (identity && typeof identity === 'object') {
        const identityNode = {};
        if (identity.identityProvider) {
            identityNode.identityProvider = colors.blue(identity.identityProvider);
        }
        if (identity.listenerRegistered === true) {
            identityNode.status = colors.green('registered');
        }
        tree[colors.gray('Identity Management')] = identityNode;
    }
    return tree;
}

/**
 * Create troubleshooting hints for components that are stuck in progress.
 *
 * @param {string} deploymentStatus the component's deployment status
 * @param {object} component an ODA Component custom resource
 * @param {{exposedAPIs?: object[]}} children the ExposedAPIs in the component's namespace
 * @returns {string} the troubleshooting text, or '' if there is nothing to add
 */
export function createTroubleshootingText(deploymentStatus, component, children = {}) {
    let text = '';
    if (deploymentStatus === 'In-Progress-CompCon') {
        text += TROUBLESHOOTING + colors.yellow('Component controller is still configuring APIs.') + '\n';
        const apis = componentApis(component, children);
        if (!apis.every((api) => api.url)) {
            text += TROUBLESHOOTING
                + colors.yellow('Not all APIs have a valid URL. If this problem persists, check the ')
                + 'exposedapis.oda.tmforum.org'
                + colors.yellow(' custom resource and the configuration of any Service Mesh and/or API Gateway that is being used.')
                + '\n';
        }
        if (!apis.every((api) => api.ready)) {
            text += TROUBLESHOOTING
                + colors.yellow('Not all APIs are ready. If this problem persists, check Pods that are implementing the API. Check they are ready to receive HTTP traffic at the configured port.')
                + '\n';
        }
    }

    if (deploymentStatus === 'In-Progress-IDConfOp') {
        text += TROUBLESHOOTING + colors.yellow('Component controller is still configuring Identity Management.') + '\n';
        text += TROUBLESHOOTING + colors.yellow('If this problem persists, check the configuration of the Identity Management system and the logs of the Component Controller.') + '\n';
    }
    return text;
}
