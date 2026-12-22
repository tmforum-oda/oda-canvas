// This TDD uses a utility library to interact with the technical implementation of a specific canvas.
// Replace the library with your own implementation library if you use a different implementation technology.
const resourceInventoryUtils = require('resource-inventory-utils-kubernetes');

const { Given, When, Then, After, AfterAll, setDefaultTimeout } = require('@cucumber/cucumber');
const { execSync } = require('child_process');
const chai = require('chai');
const chaiHttp = require('chai-http');
const assert = require('assert');
chai.use(chaiHttp);

const NAMESPACE = 'components';
const API_DEPLOY_TIMEOUT = 30 * 1000; // 30 seconds
const API_URL_TIMEOUT = 60 * 1000; // 60 seconds
const API_READY_TIMEOUT = 120 * 1000; // 120 seconds
const TIMEOUT_BUFFER = 5 * 1000; // 5 seconds as additional buffer to the timeouts above for the wrapping function
const DEBUG_LOGS = false; // set to true for verbose debugging

setDefaultTimeout(20 * 1000);

/**
 * Wait for a specified ExposedAPI resource to be available and assert that it was found within a specified timeout.
 *
 * @param {string} ExposedAPIName - The name of the ExposedAPI resource to check.
 * @param {string} componentName - The name of the component.
 * @returns {Promise<void>} - A Promise that resolves when the ExposedAPI resource is available.
 */
Then('I should see the {string} ExposedAPI resource on the {string} component', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPIName, componentName) {
  console.log('\n=== Starting ExposedAPI Resource Verification ===');
  console.log(`Verifying ExposedAPI '${ExposedAPIName}' on component '${componentName}'`);
  
  let apiResource = null;
  var startTime = performance.now();
  var endTime;
  let namespace = global.namespace || NAMESPACE;
  let componentSegmentName = this.componentSegmentName || null;
  try {
    // Wait until the ExposedAPI resource is found or the timeout is reached
    while (apiResource == null) {
      apiResource = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, namespace, { segmentName: componentSegmentName });
      endTime = performance.now();

      // Assert that the ExposedAPI resource was found within the timeout
      assert.ok(endTime - startTime < API_DEPLOY_TIMEOUT, `The ExposedAPI resource '${ExposedAPIName}' should be found within ${API_DEPLOY_TIMEOUT} milliseconds`);
      
      if (!apiResource) {
        // Brief wait before retrying
        await new Promise(resolve => setTimeout(resolve, 1000));
      }
    }
    
    console.log(`✅ Successfully found ExposedAPI '${ExposedAPIName}' on component '${componentName}' after ${Math.round(endTime - startTime)}ms`);
    
    if (DEBUG_LOGS) {
      console.log('ExposedAPI resource details:', JSON.stringify(apiResource, null, 2));
    }
    
    console.log('=== ExposedAPI Resource Verification Complete ===');

  } catch (error) {
    console.error(`❌ Error during ExposedAPI resource verification: ${error.message}`);
    console.error('Error details:');
    console.error(`- ExposedAPI name: '${ExposedAPIName}'`);
    console.error(`- Component name: '${componentName}'`);
    console.error(`- Release name: '${global.currentReleaseName}'`);
    console.error(`- Namespace: '${namespace}'`);
    console.error(`- Segment: '${componentSegmentName || 'N/A'}'`);
    console.error(`- Timeout duration: ${API_DEPLOY_TIMEOUT}ms`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    console.error('Possible causes:');
    console.error('- Component not fully deployed or ready');
    console.error('- ExposedAPI resource not created by Canvas operators');
    console.error('- Canvas API operator not running or misconfigured');
    console.error('- Component specification missing ExposedAPI definition');
    console.error('- Kubernetes RBAC issues preventing resource access');
    
    console.log('=== ExposedAPI Resource Verification Failed ===');
    throw error;
  }
});

/**
 * Wait for a specified DependentAPI resource to be available and assert that it was found within a specified timeout.
 *
 * @param {string} APIName - The name of the DependentAPI resource to check.
 * @returns {Promise<void>} - A Promise that resolves when the DependentAPI resource is available.
 */
Then('I should see the {string} DependentAPI resource on the {string} component', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (DependentAPIName, componentName) {
  let apiResource = null
  var startTime = performance.now()
  var endTime
  
  let namespace = global.namespace || NAMESPACE
  // wait until the DependentAPI resource is found or the timeout is reached
  while (apiResource == null) {
    apiResource = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, namespace)
    endTime = performance.now()
    if (!apiResource) {
      // Brief wait before retrying
      console.log(`Waiting for DependentAPI '${DependentAPIName}' on component '${componentName}' in namespace ${namespace}...`);
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
    // assert that the DependentAPI resource was found within the timeout
    assert.ok(endTime - startTime < API_DEPLOY_TIMEOUT, "The DependentAPI resource should be found within " + (API_DEPLOY_TIMEOUT) + " milliseconds")
  }
});



/**
 * Wait for a specified ExposedAPI resource to be available and assert that it was found within a specified timeout.
 *
 * @param {string} APINamspece - The name of the ExposedAPI resource to check.
 * @returns {Promise<void>} - A Promise that resolves when the API resource is available.
 */
Then('I should see the {string} ExposedAPI resource on the {string} component with specification {string}', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPI, componentName, specVersion) {
  let apiResource = null
  var startTime = performance.now()
  var endTime

  // wait until the ExposedAPI resource is found or the timeout is reached
  while (apiResource == null) {
    apiResource = await resourceInventoryUtils.getExposedAPIResource(ExposedAPI, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was found within the timeout
    assert.ok(endTime - startTime < API_DEPLOY_TIMEOUT, "The ExposedAPI resource should be found within " + API_DEPLOY_TIMEOUT + " milliseconds")
  }

  // The apiResource has a spec with a specification that is now an object (previously array) of strings
  // assert that the object contains the specVersion
  const specification = apiResource?.spec?.specification

  assert.ok(specification && specification.url === specVersion, "The ExposedAPI resource should have the specification " + specVersion)

});



/**
 * Wait for a specified ExposedAPI resource to be removed and assert that it was removed within a specified timeout.
 *
 * @param {string} ExposedAPIName - The name of the ExposedAPI resource to check.
 * @returns {Promise<void>} - A Promise that resolves when the ExposedAPI resource is removed.
 */
Then('I should not see the {string} ExposedAPI resource on the {string} component', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPIName, componentName) {
  // set the initial value of ExposedAPIResource to 'not null'
  let exposedAPIResource = 'not null'
  var startTime = performance.now()
  var endTime

  // wait until the ExposedAPI resource is removed or the timeout is reached
  while (exposedAPIResource != null) {
    exposedAPIResource = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was removed within the timeout
    assert.ok(endTime - startTime < API_DEPLOY_TIMEOUT, "The ExposedAPI resource should be removed within " + API_DEPLOY_TIMEOUT + " milliseconds")
  }

});


/**
 * Wait for a specified DependentAPI resource to be removed and assert that it was removed within a specified timeout.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI resource to check.
 * @returns {Promise<void>} - A Promise that resolves when the DependentAPI resource is removed.
 */
Then('I should not see the {string} DependentAPI resource on the {string} component', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (dependentAPIName, componentName) {
  // set the initial value of DependentAPIResource to 'not null'
  let dependentAPIResource = 'not null'
  var startTime = performance.now()
  var endTime

  // wait until the DependentAPI resource is removed or the timeout is reached
  while (dependentAPIResource != null) {
    dependentAPIResource = await resourceInventoryUtils.getExposedAPIResource(dependentAPIName, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was removed within the timeout
    assert.ok(endTime - startTime < API_DEPLOY_TIMEOUT, "The DependentAPI resource should be removed within " + API_DEPLOY_TIMEOUT + " milliseconds")
  }

});


/**
 * Wait for a specified ExposedAPI resource to have a URL on the Service Mesh or Gateway and assert that it was found within a specified timeout.
 *
 * @param {string} ExposedAPIName - The name of the ExposedAPI resource to check.
 * @returns {Promise<void>} - A Promise that resolves when the ExposedAPI resource has a URL on the Service Mesh or Gateway.
 */
Then('I should see the {string} ExposedAPI resource on the {string} component with a url on the Service Mesh or Gateway', {timeout : API_URL_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPIName, componentName) {
  // get the ExposedAPI resource
  let apiResource = null
  var startTime = performance.now()
  var endTime

  // wait until the ExposedAPI resource is found or the timeout is reached
  while (apiResource == null) {
    apiResource = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was found within the timeout
    assert.ok(endTime - startTime < API_URL_TIMEOUT, "The url should be found within " + API_URL_TIMEOUT + " milliseconds")

    // check if there is a url on the ExposedAPI resource status
    if ((!apiResource) || (!apiResource.hasOwnProperty('status')) || (!apiResource.status.hasOwnProperty('apiStatus')) || (!apiResource.status.apiStatus.hasOwnProperty('url'))) {
      apiResource = null // reset the apiResource to null so that we can try again
    }
  }

});

Then('I should see the {string} ExposedAPI resource on the {string} component with an implementation ready status on the Service Mesh or Gateway', {timeout : API_READY_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPIName, componentName) {
  // get the ExposedAPI resource
  let apiResource = null
  var startTime = performance.now()
  var endTime

  // wait until the ExposedAPI resource is found or the timeout is reached
  while (apiResource == null) {
    apiResource = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was found within the timeout
    assert.ok(endTime - startTime < API_READY_TIMEOUT, "The ready status should be found within " + API_READY_TIMEOUT + " milliseconds")

    // check if there is a url on the ExposedAPI resource status
    if ((!apiResource) || (!apiResource.hasOwnProperty('status')) || (!apiResource.status.hasOwnProperty('implementation')) || (!apiResource.status.implementation.hasOwnProperty('ready'))) {
      apiResource = null // reset the apiResource to null so that we can try again
    } else if (!(apiResource.status.implementation.ready == true)) {
      apiResource = null // reset the apiResource to null so that we can try again
    }
  }
});

Then('I should see the {string} DependentAPI resource on the {string} component with a ready status', {timeout : API_READY_TIMEOUT + TIMEOUT_BUFFER},  async function (DependentAPIName, componentName) {
  // get the DependentAPI resource
  let apiResource = null
  var startTime = performance.now()
  var endTime
  // wait until the DependentAPI resource is found or the timeout is reached
  while (apiResource == null) {
    apiResource = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, NAMESPACE)
    endTime = performance.now()

    // assert that the ExposedAPI resource was found within the timeout
    assert.ok(endTime - startTime < API_READY_TIMEOUT, "The ready status should be found within " + API_READY_TIMEOUT + " milliseconds")

    // check if there is a url on the ExposedAPI resource status
    if ((!apiResource) || (!apiResource.hasOwnProperty('status')) || (!apiResource.status.hasOwnProperty('implementation')) || (!apiResource.status.implementation.hasOwnProperty('ready'))) {
      apiResource = null // reset the apiResource to null so that we can try again
    } else if (!(apiResource.status.implementation.ready == true)) {
      apiResource = null // reset the apiResource to null so that we can try again
    }
  }


});

/**
 * Wait until a DependentAPI has the given specification, for example after the component was upgraded.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI.
 * @param {string} componentName - The name of the component that the DependentAPI belongs to.
 * @param {string} specificationUrl - The url of the specification.
 */
Then('I should see the {string} DependentAPI resource on the {string} component with specification {string}', {timeout : API_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (DependentAPIName, componentName, specificationUrl) {
  const startTime = performance.now()
  let url
  do {
    if (url) await new Promise(resolve => setTimeout(resolve, 500))
    const dependentAPI = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, global.namespace || NAMESPACE)
    url = dependentAPI?.spec?.specification?.url || 'none'
  } while (url !== specificationUrl && performance.now() - startTime < API_DEPLOY_TIMEOUT)
  assert.equal(url, specificationUrl, `The '${DependentAPIName}' DependentAPI should have the changed specification`)
});

/**
 * Assert that a DependentAPI isn't ready, because no other component provides the API yet.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI.
 * @param {string} componentName - The name of the component that the DependentAPI belongs to.
 */
Then('the {string} DependentAPI resource on the {string} component should not be ready', async function (DependentAPIName, componentName) {
  const dependentAPI = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, global.namespace || NAMESPACE)
  assert.ok(dependentAPI, `The '${DependentAPIName}' DependentAPI on the '${componentName}' component should exist`)
  assert.notStrictEqual(dependentAPI.status?.implementation?.ready, true, `The '${DependentAPIName}' DependentAPI should not be ready, but it is connected to '${dependentAPI.status?.depapiStatus?.url}'`)
});

/**
 * Assert that a ready DependentAPI is connected to an ExposedAPI with the same specification on
 * another component. A component never connects to its own ExposedAPIs, even when one of them provides the API it depends on.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI.
 * @param {string} componentName - The name of the component that the DependentAPI belongs to.
 */
Then('the {string} DependentAPI resource on the {string} component should be connected to another component', {timeout : API_READY_TIMEOUT + TIMEOUT_BUFFER}, async function (DependentAPIName, componentName) {
  const namespace = global.namespace || NAMESPACE
  const startTime = performance.now()
  let url, providers
  // After the specification has changed, the DependentAPI keeps its old provider for a moment
  do {
    if (providers) await new Promise(resolve => setTimeout(resolve, 1000))
    const dependentAPI = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, namespace)
    url = dependentAPI?.status?.depapiStatus?.url
    providers = (await resourceInventoryUtils.getExposedAPIResources(namespace))
      .filter(exposedAPI => url && exposedAPI.status?.apiStatus?.url === url && exposedAPI.spec?.specification?.url === dependentAPI.spec?.specification?.url)
      .map(exposedAPI => exposedAPI.metadata.labels?.['oda.tmforum.org/componentName'])
  } while (providers.length === 0 && performance.now() - startTime < API_READY_TIMEOUT)
  assert.ok(providers.length > 0, `The '${DependentAPIName}' DependentAPI should be connected to an ExposedAPI with its specification in namespace '${namespace}', but its url is '${url}'`)
  assert.ok(!providers.includes(componentName), `The '${DependentAPIName}' DependentAPI should not be connected to its own component '${componentName}'`)
  console.log(`✅ The '${DependentAPIName}' DependentAPI is connected to the '${providers.join(', ')}' component`)
});

/**
 * Wait until a DependentAPI is disconnected: not ready, and without a url.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI.
 * @param {string} componentName - The name of the component that the DependentAPI belongs to.
 */
Then('the {string} DependentAPI resource on the {string} component should be disconnected', {timeout : API_READY_TIMEOUT + TIMEOUT_BUFFER}, async function (DependentAPIName, componentName) {
  const startTime = performance.now()
  let status
  do {
    if (status) await new Promise(resolve => setTimeout(resolve, 500))
    const dependentAPI = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, global.namespace || NAMESPACE)
    assert.ok(dependentAPI, `The '${DependentAPIName}' DependentAPI on the '${componentName}' component should exist`)
    status = dependentAPI.status || {}
  } while ((status.implementation?.ready !== false || status.depapiStatus?.url) && performance.now() - startTime < API_READY_TIMEOUT)
  assert.strictEqual(status.implementation?.ready, false, `The '${DependentAPIName}' DependentAPI should not be ready`)
  assert.ok(!status.depapiStatus?.url, `The '${DependentAPIName}' DependentAPI should have no url, but it is '${status.depapiStatus?.url}'`)
});

/**
 * Assert that the Canvas service inventory has an entry for a DependentAPI, with its url, or that it has none.
 *
 * @param {string} have - 'have' or 'not have'.
 * @param {string} DependentAPIName - The name of the DependentAPI.
 * @param {string} componentName - The name of the component that the DependentAPI belongs to.
 */
Then(/^the service inventory should (have|not have) an entry for the '([^']*)' DependentAPI on the '([^']*)' component$/, async function (have, DependentAPIName, componentName) {
  const entries = await resourceInventoryUtils.getServiceInventoryEntries(componentName, DependentAPIName)
  assert.equal(entries.length, have === 'have' ? 1 : 0, `The service inventory should ${have} an entry for the '${DependentAPIName}' DependentAPI, but it has ${entries.length}`)
  if (have === 'have') {
    const dependentAPI = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, global.namespace || NAMESPACE)
    const url = entries[0].serviceCharacteristic.find(item => item.name === 'url')?.value
    assert.equal(url, dependentAPI.status.depapiStatus.url, 'The service inventory should have the url of the DependentAPI')
  }
});

/**
 * Stop or start the implementation of an ExposedAPI: scale the Deployment behind its service to 0 or 1 replicas.
 *
 * @param {string} ExposedAPIName - The name of the ExposedAPI.
 * @param {string} componentName - The name of the component that the ExposedAPI belongs to.
 * @param {string} action - 'stopped' or 'started'.
 */
When(/^the implementation of the '([^']*)' ExposedAPI on the '([^']*)' component is (stopped|started)$/, async function (ExposedAPIName, componentName, action) {
  const namespace = global.namespace || NAMESPACE
  const exposedAPI = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, namespace)
  assert.ok(exposedAPI, `The '${ExposedAPIName}' ExposedAPI on the '${componentName}' component should exist`)
  await resourceInventoryUtils.scaleServiceDeployment(exposedAPI.spec.implementation, namespace, action === 'started' ? 1 : 0)
});

/**
 * Wait until the API operator has set an ExposedAPI to ready or to not ready.
 *
 * @param {string} ExposedAPIName - The name of the ExposedAPI.
 * @param {string} componentName - The name of the component that the ExposedAPI belongs to.
 * @param {string} status - 'ready' or 'not ready'.
 */
Then(/^the '([^']*)' ExposedAPI resource on the '([^']*)' component should be '(ready|not ready)'$/, {timeout : API_READY_TIMEOUT + TIMEOUT_BUFFER}, async function (ExposedAPIName, componentName, status) {
  const startTime = performance.now()
  let ready
  do {
    if (ready !== undefined) await new Promise(resolve => setTimeout(resolve, 500))
    const exposedAPI = await resourceInventoryUtils.getExposedAPIResource(ExposedAPIName, componentName, global.namespace || NAMESPACE)
    ready = exposedAPI?.status?.implementation?.ready ?? null
  } while (ready !== (status === 'ready') && performance.now() - startTime < API_READY_TIMEOUT)
  assert.strictEqual(ready, status === 'ready', `The '${ExposedAPIName}' ExposedAPI on the '${componentName}' component should be ${status}`)
});

// ---------------------------------------------------------------------------
// Canvas info service availability (UC007-F004)
//
// These steps stop the canvas info service, or switch the Dependency Management
// operator to a disabled canvas info service, on the Canvas the tests run on.
// The After hook below always puts both back, because the other UC007 features
// need the canvas info service: their components find their dependencies there.
// ---------------------------------------------------------------------------

const CANVAS_NAMESPACE = 'canvas';
const CANVAS_INFO_DEPLOYMENT = 'canvas-info-service';
const DEPENDENCY_OPERATOR_DEPLOYMENT = 'canvas-depapi-op';
const CANVAS_INFO_ENDPOINT_ENV = 'CANVAS_INFO_ENDPOINT';
const ROLLOUT_TIMEOUT = 180 * 1000; // 180 seconds
// the operator retries a failed registration every 30 seconds, after a first wait of 30 seconds
const SVCINV_SYNC_TIMEOUT = 150 * 1000; // 150 seconds
const KUBECTL_TIMEOUT = 30 * 1000;

// The value of CANVAS_INFO_ENDPOINT on the operator before a step changed it, so the
// After hook can put it back. undefined: not changed by a step.
let savedCanvasInfoEndpoint;

function kubectl (args, timeout = KUBECTL_TIMEOUT) {
  return execSync('kubectl ' + args, { encoding: 'utf-8', timeout: timeout, stdio: ['ignore', 'pipe', 'pipe'] });
}

function getDeployment (name) {
  return JSON.parse(kubectl(`get deployment ${name} -n ${CANVAS_NAMESPACE} -o json`));
}

function waitForRollout (name) {
  kubectl(`rollout status deployment/${name} -n ${CANVAS_NAMESPACE} --timeout=${ROLLOUT_TIMEOUT / 1000}s`, ROLLOUT_TIMEOUT + KUBECTL_TIMEOUT);
}

// The env entry of the operator container, or undefined if the variable isn't set
function getOperatorEnv (name) {
  const container = getDeployment(DEPENDENCY_OPERATOR_DEPLOYMENT).spec.template.spec.containers[0];
  return (container.env || []).find(env => env.name === name);
}

function scaleCanvasInfo (replicas) {
  if (getDeployment(CANVAS_INFO_DEPLOYMENT).spec.replicas === replicas) return;
  console.log(`Scaling deployment ${CANVAS_INFO_DEPLOYMENT} to ${replicas} replicas`);
  kubectl(`scale deployment ${CANVAS_INFO_DEPLOYMENT} -n ${CANVAS_NAMESPACE} --replicas=${replicas}`);
  if (replicas > 0) {
    waitForRollout(CANVAS_INFO_DEPLOYMENT);
  } else {
    try {
      kubectl(`wait --for=delete pod -l app=${CANVAS_INFO_DEPLOYMENT} -n ${CANVAS_NAMESPACE} --timeout=${ROLLOUT_TIMEOUT / 1000}s`, ROLLOUT_TIMEOUT + KUBECTL_TIMEOUT);
    } catch (error) {
      // the pod may be gone before the wait starts
      if (!String(error.stderr || error.message).includes('no matching resources found')) throw error;
    }
  }
}

function setOperatorCanvasInfoEndpoint (value) {
  // value undefined removes the variable, so the operator uses its default address
  const assignment = value === undefined ? `${CANVAS_INFO_ENDPOINT_ENV}-` : `${CANVAS_INFO_ENDPOINT_ENV}=${value}`;
  console.log(`Setting ${assignment} on deployment ${DEPENDENCY_OPERATOR_DEPLOYMENT}`);
  kubectl(`set env deployment/${DEPENDENCY_OPERATOR_DEPLOYMENT} -n ${CANVAS_NAMESPACE} ${assignment}`);
  waitForRollout(DEPENDENCY_OPERATOR_DEPLOYMENT);
}

function restoreOperatorCanvasInfoEndpoint () {
  if (savedCanvasInfoEndpoint === undefined) return;
  setOperatorCanvasInfoEndpoint(savedCanvasInfoEndpoint.value);
  savedCanvasInfoEndpoint = undefined;
}

/**
 * Wait until the DependentAPI resource has a url and the given status.depapiStatus.svcInvSync value.
 *
 * @param {string} DependentAPIName - The name of the DependentAPI resource to check.
 * @param {string} componentName - The name of the component.
 * @param {string} svcInvSync - The expected service inventory sync: 'ok', 'failed' or 'disabled'.
 * @returns {Promise<object>} - The DependentAPI resource.
 */
async function waitForServiceInventorySync (DependentAPIName, componentName, svcInvSync) {
  const startTime = performance.now();
  let depapiStatus = null;
  while (true) {
    const apiResource = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, NAMESPACE);
    depapiStatus = apiResource && apiResource.status && apiResource.status.depapiStatus;
    if (depapiStatus && depapiStatus.url && depapiStatus.svcInvSync === svcInvSync) {
      return apiResource;
    }
    assert.ok(performance.now() - startTime < SVCINV_SYNC_TIMEOUT,
      `The '${DependentAPIName}' DependentAPI should have a url and svcInvSync '${svcInvSync}' within ${SVCINV_SYNC_TIMEOUT} milliseconds, last depapiStatus: ${JSON.stringify(depapiStatus)}`);
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
}

Given('the canvas info service is stopped', { timeout: ROLLOUT_TIMEOUT + 2 * KUBECTL_TIMEOUT }, function () {
  scaleCanvasInfo(0);
});

When('the canvas info service is started', { timeout: ROLLOUT_TIMEOUT + 2 * KUBECTL_TIMEOUT }, function () {
  scaleCanvasInfo(1);
});

Given('the Dependency Management operator has the canvas info service disabled', { timeout: ROLLOUT_TIMEOUT + 2 * KUBECTL_TIMEOUT }, function () {
  if (savedCanvasInfoEndpoint === undefined) {
    savedCanvasInfoEndpoint = { value: (getOperatorEnv(CANVAS_INFO_ENDPOINT_ENV) || {}).value };
  }
  setOperatorCanvasInfoEndpoint('');
});

When('the Dependency Management operator uses the canvas info service again', { timeout: ROLLOUT_TIMEOUT + 2 * KUBECTL_TIMEOUT }, function () {
  restoreOperatorCanvasInfoEndpoint();
});

Then('the {string} DependentAPI resource on the {string} component has a url and a service inventory sync of {string}', { timeout: SVCINV_SYNC_TIMEOUT + TIMEOUT_BUFFER }, async function (DependentAPIName, componentName, svcInvSync) {
  const apiResource = await waitForServiceInventorySync(DependentAPIName, componentName, svcInvSync);
  if (svcInvSync === 'failed') {
    assert.ok(apiResource.status.depapiStatus.svcInvSyncMessage, `The '${DependentAPIName}' DependentAPI should give the cause of the failure in svcInvSyncMessage`);
  }
  if (svcInvSync === 'ok') {
    assert.ok(apiResource.status.depapiStatus.svcInvID, `The '${DependentAPIName}' DependentAPI should have the id of its Service Inventory entry in svcInvID`);
  }
});

Then('the {string} DependentAPI resource on the {string} component is not ready', async function (DependentAPIName, componentName) {
  const apiResource = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, NAMESPACE);
  assert.ok(apiResource, `The '${DependentAPIName}' DependentAPI should exist`);
  const ready = apiResource.status && apiResource.status.implementation && apiResource.status.implementation.ready;
  assert.notStrictEqual(ready, true, `The '${DependentAPIName}' DependentAPI should not be ready`);
});

Then('the Service Inventory has an entry for the {string} DependentAPI resource on the {string} component', async function (DependentAPIName, componentName) {
  const apiResource = await resourceInventoryUtils.getDependentAPIResource(DependentAPIName, componentName, NAMESPACE);
  const svcInvID = apiResource && apiResource.status && apiResource.status.depapiStatus && apiResource.status.depapiStatus.svcInvID;
  assert.ok(svcInvID, `The '${DependentAPIName}' DependentAPI should have a svcInvID`);
  const service = JSON.parse(kubectl(`exec -n ${CANVAS_NAMESPACE} deployment/${CANVAS_INFO_DEPLOYMENT} -- wget -qO- --header=accept:application/json http://info.canvas.svc.cluster.local/service/${svcInvID}`));
  const characteristic = (name) => ((service.serviceCharacteristic || []).find(c => c.name === name) || {}).value;
  assert.strictEqual(characteristic('componentName'), componentName, 'The Service Inventory entry should belong to the component');
  assert.strictEqual(characteristic('url'), apiResource.status.depapiStatus.url, 'The Service Inventory entry should have the url of the DependentAPI');
});

// Puts the Canvas back after each UC007-F004 scenario, whether it passed or not.
// Each restore is attempted even if the other one fails, so a failed operator
// rollout cannot leave the canvas info service scaled down for later features.
After({ tags: '@UC007-F004', timeout: 2 * ROLLOUT_TIMEOUT + 4 * KUBECTL_TIMEOUT }, function () {
  const errors = [];
  for (const restore of [restoreOperatorCanvasInfoEndpoint, () => scaleCanvasInfo(1)]) {
    try {
      restore();
    } catch (error) {
      errors.push(error);
    }
  }
  if (errors.length > 0) {
    throw new Error(`Restoring the Canvas after UC007-F004 failed: ${errors.map(e => e.message).join('; ')}`);
  }
});
