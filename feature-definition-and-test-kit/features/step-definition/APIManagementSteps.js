// This TDD uses a utility library to interact with the technical implementation of a specific canvas.
// Replace the library with your own implementation library if you use a different implementation technology.
const resourceInventoryUtils = require('resource-inventory-utils-kubernetes');

const { Given, When, Then, AfterAll, setDefaultTimeout } = require('@cucumber/cucumber');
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
