import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { stripVTControlCharacters as strip } from 'node:util';
import colors from 'colors';
import {
    DEFAULT_NAMESPACE,
    DEPLOYMENT_STATUS_DESCRIPTIONS,
    parseArgs,
    getCrdVersion,
    getDeploymentStatus,
    formatDeploymentStatus,
    apiStatus,
    belongsToComponent,
    formatApiStatuses,
    buildComponentTree,
    createTroubleshootingText,
} from '../lib/componentTree.js';

// colors disables itself when stdout is not a TTY (e.g. in CI); force it on so
// the colour assertions are deterministic.
colors.enable();

// Recursively strip ANSI colour codes from the keys and values of a tree.
function stripTree(value) {
    if (typeof value === 'string') {
        return strip(value);
    }
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [strip(k), stripTree(v)]));
}

const COMPONENT_NAME = 'pc-productcatalogmanagement';
const COMPONENT_UID = '821d73a9-c11b-44c9-be3f-da203f477955';

function api(name, overrides = {}) {
    return {
        name,
        url: `https://localhost/pc/${name}`,
        developerUI: `https://localhost/pc/${name}/docs`,
        ready: true,
        ...overrides,
    };
}

// An ExposedAPI custom resource of the component, as the API operator reports it.
function exposedAPI(name, segment, overrides = {}) {
    const status = api(name, overrides);
    return {
        metadata: { name, labels: { 'oda.tmforum.org/componentName': COMPONENT_NAME } },
        spec: { segment },
        status: {
            apiStatus: { url: status.url, developerUI: status.developerUI },
            implementation: { ready: status.ready },
        },
    };
}

// Modelled on a deployed pc-productcatalogmanagement component. Its status holds
// only the deployment status: the API and identity status is in its children.
function completeComponent() {
    return {
        metadata: { name: COMPONENT_NAME, uid: COMPONENT_UID },
        status: { 'summary/status': { deployment_status: 'Complete' } },
    };
}

// An ExposedAPI of another component in the same namespace: never shown.
const otherComponentAPI = {
    metadata: { name: 'other-component-api', labels: { 'oda.tmforum.org/componentName': 'other' } },
    spec: { segment: 'coreFunction' },
    status: { implementation: { ready: false } },
};

function completeChildren() {
    return {
        exposedAPIs: [
            exposedAPI('productcatalogmanagement-v4', 'coreFunction'),
            exposedAPI('promotionmanagement-v4', 'coreFunction'),
            exposedAPI('metrics', 'managementFunction', { developerUI: undefined }),
            exposedAPI('userrolesandpermissions-v5', 'securityFunction'),
            otherComponentAPI,
        ],
        identityConfigs: [{
            metadata: { name: COMPONENT_NAME, ownerReferences: [{ kind: 'Component', uid: COMPONENT_UID }] },
            status: { identityConfig: { identityProvider: 'Keycloak', listenerRegistered: true } },
        }],
    };
}

describe('parseArgs', () => {
    it('defaults to the components namespace', () => {
        assert.deepEqual(parseArgs([], {}), { namespace: DEFAULT_NAMESPACE, help: false });
    });

    it('uses the NAMESPACE environment variable', () => {
        assert.equal(parseArgs([], { NAMESPACE: 'from-env' }).namespace, 'from-env');
    });

    for (const flag of ['-n', '--namespace']) {
        it(`lets ${flag} override the environment`, () => {
            assert.equal(parseArgs([flag, 'from-arg'], { NAMESPACE: 'from-env' }).namespace, 'from-arg');
        });

        it(`returns an error when ${flag} has no value`, () => {
            assert.equal(parseArgs([flag], {}).error, `Please provide the namespace value after ${flag}`);
        });
    }

    for (const flag of ['-h', '--help']) {
        it(`recognises ${flag}`, () => {
            assert.equal(parseArgs([flag], {}).help, true);
        });
    }

    it('does not treat a namespace value as a flag', () => {
        assert.deepEqual(parseArgs(['-n', '-h'], {}), { namespace: '-h', help: false });
    });
});

describe('getCrdVersion', () => {
    it('prefers the storage version from the CRD spec', () => {
        const crd = {
            spec: { versions: [{ name: 'v1beta4', storage: false }, { name: 'v1', storage: true }] },
            status: { storedVersions: ['v1beta4'] },
        };
        assert.equal(getCrdVersion(crd), 'v1');
    });

    it('falls back to the most recent stored version', () => {
        const crd = { status: { storedVersions: ['v1beta3', 'v1beta4', 'v1'] } };
        assert.equal(getCrdVersion(crd), 'v1');
    });

    it('returns undefined when no version information is present', () => {
        assert.equal(getCrdVersion({}), undefined);
    });
});

describe('getDeploymentStatus', () => {
    it('reads the summary deployment status', () => {
        assert.equal(getDeploymentStatus(completeComponent()), 'Complete');
    });

    it('returns Starting when the component has no status yet', () => {
        assert.equal(getDeploymentStatus({ metadata: { name: 'new' } }), 'Starting');
    });

    it('returns Starting when the status has no summary yet', () => {
        assert.equal(getDeploymentStatus({ status: {} }), 'Starting');
    });
});

describe('formatDeploymentStatus', () => {
    it('shows Complete in green', () => {
        const line = formatDeploymentStatus('Complete');
        assert.equal(strip(line), 'Deployment Status: Complete');
        assert.ok(line.includes(colors.green('Complete')));
    });

    for (const [status, description] of Object.entries(DEPLOYMENT_STATUS_DESCRIPTIONS)) {
        it(`describes ${status} in yellow`, () => {
            const line = formatDeploymentStatus(status);
            assert.equal(strip(line), `Deployment Status: ${status} : ${description}`);
            assert.ok(line.includes(colors.yellow(`${status} : ${description}`)));
        });
    }

    it('shows only one line for Starting (no trailing Unknown)', () => {
        assert.ok(!strip(formatDeploymentStatus('Starting')).includes('Unknown'));
    });

    it('shows unrecognised statuses as Unknown in red', () => {
        const line = formatDeploymentStatus('Something-New');
        assert.equal(strip(line), 'Deployment Status: Unknown (Something-New)');
        assert.ok(line.includes(colors.red('Unknown (Something-New)')));
    });
});

describe('formatApiStatuses', () => {
    it('keys APIs by name with url, ready and developerUI', () => {
        const result = stripTree(formatApiStatuses([api('a'), api('b', { developerUI: undefined })]));
        assert.deepEqual(result, {
            a: { url: 'https://localhost/pc/a', ready: 'true', developerUI: 'https://localhost/pc/a/docs' },
            b: { url: 'https://localhost/pc/b', ready: 'true' },
        });
    });

    it('flags APIs with no URL that are not ready', () => {
        const result = stripTree(formatApiStatuses([api('a', { url: undefined, ready: false, developerUI: undefined })]));
        assert.deepEqual(result, { a: { url: 'Not created yet', ready: 'false' } });
    });

    it('does not modify the input statuses', () => {
        const input = [api('a')];
        const copy = structuredClone(input);
        formatApiStatuses(input);
        assert.deepEqual(input, copy);
    });

    it('handles a missing API list', () => {
        assert.deepEqual(formatApiStatuses(undefined), {});
    });
});

describe('apiStatus', () => {
    it('reads the URL, developer UI and readiness from the ExposedAPI', () => {
        assert.deepEqual(apiStatus(exposedAPI('a', 'coreFunction')), api('a'));
    });

    it('is not ready until the API operator reports it', () => {
        assert.deepEqual(apiStatus({ metadata: { name: 'a' } }), {
            name: 'a', url: undefined, developerUI: undefined, ready: false,
        });
    });
});

describe('belongsToComponent', () => {
    it('matches the componentName label', () => {
        assert.ok(belongsToComponent(exposedAPI('a', 'coreFunction'), completeComponent()));
    });

    it('matches an owner reference to the component', () => {
        const child = { metadata: { ownerReferences: [{ kind: 'Component', uid: COMPONENT_UID }] } };
        assert.ok(belongsToComponent(child, completeComponent()));
    });

    it('ignores children of other components', () => {
        const child = { metadata: { labels: { 'oda.tmforum.org/componentName': 'other' } } };
        assert.ok(!belongsToComponent(child, completeComponent()));
    });
});

describe('buildComponentTree', () => {
    it('builds the APIs and Identity Management tree for a complete component', () => {
        assert.deepEqual(stripTree(buildComponentTree(completeComponent(), completeChildren())), {
            APIs: {
                coreFunction: {
                    'productcatalogmanagement-v4': {
                        url: 'https://localhost/pc/productcatalogmanagement-v4',
                        ready: 'true',
                        developerUI: 'https://localhost/pc/productcatalogmanagement-v4/docs',
                    },
                    'promotionmanagement-v4': {
                        url: 'https://localhost/pc/promotionmanagement-v4',
                        ready: 'true',
                        developerUI: 'https://localhost/pc/promotionmanagement-v4/docs',
                    },
                },
                managementFunction: {
                    metrics: { url: 'https://localhost/pc/metrics', ready: 'true' },
                },
                securityFunction: {
                    'userrolesandpermissions-v5': {
                        url: 'https://localhost/pc/userrolesandpermissions-v5',
                        ready: 'true',
                        developerUI: 'https://localhost/pc/userrolesandpermissions-v5/docs',
                    },
                },
            },
            'Identity Management': { identityProvider: 'Keycloak', status: 'registered' },
        });
    });

    it('returns an empty tree for a component with no children yet', () => {
        assert.deepEqual(buildComponentTree({ metadata: { name: 'new' } }), {});
        assert.deepEqual(buildComponentTree({ metadata: { name: 'new' } }, completeChildren()), {});
    });

    it('omits empty API groups', () => {
        const children = completeChildren();
        children.exposedAPIs = children.exposedAPIs.filter((child) => child.spec.segment === 'coreFunction');
        assert.deepEqual(Object.keys(stripTree(buildComponentTree(completeComponent(), children)).APIs), ['coreFunction']);
    });

    it('does not show registered until the listener is registered', () => {
        const children = completeChildren();
        children.identityConfigs[0].status.identityConfig.listenerRegistered = false;
        assert.deepEqual(stripTree(buildComponentTree(completeComponent(), children))['Identity Management'], {
            identityProvider: 'Keycloak',
        });
    });
});

describe('createTroubleshootingText', () => {
    it('returns no text for a complete component', () => {
        assert.equal(createTroubleshootingText('Complete', completeComponent(), completeChildren()), '');
    });

    it('reports APIs still being configured', () => {
        const text = strip(createTroubleshootingText('In-Progress-CompCon', completeComponent(), completeChildren()));
        assert.equal(text, 'Troubleshooting: Component controller is still configuring APIs.\n');
    });

    it('reports APIs without a URL', () => {
        const children = completeChildren();
        delete children.exposedAPIs[2].status.apiStatus.url;
        const text = strip(createTroubleshootingText('In-Progress-CompCon', completeComponent(), children));
        assert.match(text, /Not all APIs have a valid URL/);
        assert.doesNotMatch(text, /Not all APIs are ready/);
    });

    it('reports APIs that are not ready', () => {
        const children = completeChildren();
        children.exposedAPIs[3].status.implementation.ready = false;
        const text = strip(createTroubleshootingText('In-Progress-CompCon', completeComponent(), children));
        assert.match(text, /Not all APIs are ready/);
        assert.doesNotMatch(text, /Not all APIs have a valid URL/);
    });

    it('handles an in-progress component with no APIs yet', () => {
        const text = strip(createTroubleshootingText('In-Progress-CompCon', { status: {} }));
        assert.equal(text, 'Troubleshooting: Component controller is still configuring APIs.\n');
    });

    it('reports Identity Management still being configured', () => {
        const text = strip(createTroubleshootingText('In-Progress-IDConfOp', completeComponent()));
        assert.equal(
            text,
            'Troubleshooting: Component controller is still configuring Identity Management.\n'
            + 'Troubleshooting: If this problem persists, check the configuration of the Identity Management system and the logs of the Component Controller.\n',
        );
    });
});
