// This TDD uses a utility library to interact with the technical implementation of a specific canvas.
// Replace the library with your own implementation library if you use a different implementation technology.
const resourceInventoryUtils = require('resource-inventory-utils-kubernetes');
const packageManagerUtils = require('package-manager-utils-helm');
const identityManagerUtils = require('identity-manager-utils-keycloak');

const { Given, When, Then, After, setDefaultTimeout, Before } = require('@cucumber/cucumber');
const chai = require('chai');
const chaiHttp = require('chai-http');
const assert = require('assert');
chai.use(chaiHttp);

const NAMESPACE = 'components';
const DEFAULT_RELEASE_NAME = 'ctk';
const COMPONENT_DEPLOY_TIMEOUT = 600 * 1000; // 10 minutes
const UNINSTALL_TIMEOUT = 300 * 1000; // 5 minutes
const TIMEOUT_BUFFER = 5 * 1000; // 5 seconds as additional buffer to the timeouts above for the wrapping function
const CLEANUP_PACKAGE = false; // set to true to uninstall the package after each Scenario
const DEBUG_LOGS = false; // set to true to log the controller logs after each failed Scenario
global.currentReleaseName = null;
global.namespace = null;

setDefaultTimeout(20 * 1000);



//Allow skipping tests
Before({ tags: '@SkipTest' }, async function () {
  console.log('Skipping scenario.');
  return 'skipped';
});



/**
 * Verify the given package includes a component that has a specified number of ExposedAPIs in a specific segment.
 *
 * @param {string} componentPackage - The name of the example package.
 * @param {string} numberOfAPIs - The expected number of ExposedAPIs in the component segment.
 * @param {string} componentSegmentName - The name of the component segment.
 * @returns {Promise<void>} - A Promise that resolves when the verification is complete.
 */
Given('an example package {string} with {string} ExposedAPI in its {string} segment', async function (componentPackage, numberOfAPIs, componentSegmentName) {
  console.log('\n=== Starting Package ExposedAPI Verification ===');
  console.log(`Verifying package '${componentPackage}' has ${numberOfAPIs} ExposedAPI(s) in '${componentSegmentName}' segment`);

  try {
    this.componentSegmentName = componentSegmentName;
    const exposedAPIs = packageManagerUtils.getExposedAPIsFromPackage(componentPackage, 'ctk', componentSegmentName);

    // Assert that there are the correct number of ExposedAPIs in the componentSegment
    assert.ok(exposedAPIs.length == numberOfAPIs, `The '${componentSegmentName}' segment should contain ${numberOfAPIs} ExposedAPI(s), but found ${exposedAPIs.length}`);
    
    console.log(`✅ Successfully verified ${exposedAPIs.length} ExposedAPI(s) in '${componentSegmentName}' segment`);
    
    if (DEBUG_LOGS) {
      console.log('Found ExposedAPIs:', JSON.stringify(exposedAPIs, null, 2));
    }
    
    console.log('=== Package ExposedAPI Verification Complete ===');

  } catch (error) {
    console.error(`❌ Error during package ExposedAPI verification: ${error.message}`);
    console.error('Error details:');
    console.error(`- Package: '${componentPackage}'`);
    console.error(`- Expected ExposedAPIs: ${numberOfAPIs}`);
    console.error(`- Component segment: '${componentSegmentName}'`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    console.error('Possible causes:');
    console.error('- Package does not exist or is not accessible');
    console.error('- Component segment not found in package');
    console.error('- ExposedAPI definitions missing or malformed in package');
    console.error('- Package manager utility configuration issue');
    
    console.log('=== Package ExposedAPI Verification Failed ===');
    throw error;
  }
});

/**
 * Verify the given package includes a component that has a specified number of DependentAPIs in a specific segment.
 *
 * @param {string} componentPackage - The name of the example package.
 * @param {string} numberOfAPIs - The expected number of DependentAPIs in the component segment.
 * @param {string} componentSegmentName - The name of the component segment.
 * @returns {Promise<void>} - A Promise that resolves when the verification is complete.
 */
Given('an example package {string} with {string} DependentAPI in its {string} segment', async function (componentPackage, numberOfAPIs, componentSegmentName) {
  console.log('\n=== Starting Package DependentAPI Verification ===');
  console.log(`Verifying package '${componentPackage}' has ${numberOfAPIs} DependentAPI(s) in '${componentSegmentName}' segment`);

  try {
    this.componentSegmentName = componentSegmentName;
    const dependentAPIs = packageManagerUtils.getDependentAPIsFromPackage(componentPackage, 'ctk', componentSegmentName);
    
    // Assert that there are the correct number of DependentAPI in the componentSegment
    assert.ok(dependentAPIs.length == numberOfAPIs, `The '${componentSegmentName}' segment should contain ${numberOfAPIs} DependentAPI(s), but found ${dependentAPIs.length}`);
    
    console.log(`✅ Successfully verified ${dependentAPIs.length} DependentAPI(s) in '${componentSegmentName}' segment`);
    
    if (DEBUG_LOGS) {
      console.log('Found DependentAPIs:', JSON.stringify(dependentAPIs, null, 2));
    }
    
    console.log('=== Package DependentAPI Verification Complete ===');

  } catch (error) {
    console.error(`❌ Error during package DependentAPI verification: ${error.message}`);
    console.error('Error details:');
    console.error(`- Package: '${componentPackage}'`);
    console.error(`- Expected DependentAPIs: ${numberOfAPIs}`);
    console.error(`- Component segment: '${componentSegmentName}'`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    console.error('Possible causes:');
    console.error('- Package does not exist or is not accessible');
    console.error('- Component segment not found in package');
    console.error('- DependentAPI definitions missing or malformed in package');
    console.error('- Package manager utility configuration issue');
    
    console.log('=== Package DependentAPI Verification Failed ===');
    throw error;
  }
});

/**
 * Install a specified package using the packageManagerUtils.installPackage function. Use the default release name.
 *
 * @param {string} componentPackage - The name of the package to install.
 * @returns {Promise<void>} - A Promise that resolves when the package is installed.
 */
When('I install the {string} package', async function (componentPackage) {
  console.log('\n=== Starting Package Installation ===');
  console.log(`Installing package '${componentPackage}' with default release name '${DEFAULT_RELEASE_NAME}'`);
  
  try {
    global.currentReleaseName = DEFAULT_RELEASE_NAME;
    global.namespace = null
    await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, NAMESPACE);
    
    console.log(`✅ Successfully installed package '${componentPackage}' as release '${global.currentReleaseName}'`);
    console.log('=== Package Installation Complete ===');

  } catch (error) {
    console.error(`❌ Error during package installation: ${error.message}`);
    console.error('Error details:');
    console.error(`- Package: '${componentPackage}'`);
    console.error(`- Release name: '${DEFAULT_RELEASE_NAME}'`);
    console.error(`- Namespace: '${NAMESPACE}'`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    if (error.response) {
      console.error('HTTP Response error details:');
      console.error(`- Status: ${error.response.status}`);
      console.error(`- Headers: ${JSON.stringify(error.response.headers, null, 2)}`);
      console.error(`- Body: ${JSON.stringify(error.response.body, null, 2)}`);
    }
    
    console.error('Possible causes:');
    console.error('- Package not found in configured repositories');
    console.error('- Helm/package manager not properly configured');
    console.error('- Insufficient permissions to install packages');
    console.error('- Network connectivity issues to package repository');
    console.error('- Kubernetes cluster access issues');
    
    console.log('=== Package Installation Failed ===');
    throw error;
  }
});

/**
 * Install a specified package using the packageManagerUtils.installPackage function. Same as When('I install the {string} package as release {string}')
 * but with language that reflects installing as a baseline for a test (Given).
 *
 * @param {string} componentPackage - The name of the package to install.
 * @param {string} releaseName - The name of the release name.
 */
Given('a baseline {string} package installed as release {string}', async function (componentPackage, releaseName) {
  global.currentReleaseName = releaseName
  global.namespace = null
  await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, NAMESPACE)
});

/**
 * Install a specified package using the packageManagerUtils.installPackage function. Use the specified release name.
 *
 * @param {string} componentPackage - The name of the package to install.
 * @param {string} releaseName - The name of the release name.
 */
When('I install the {string} package as release {string}', async function (componentPackage, releaseName) {
  global.currentReleaseName = releaseName
  global.namespace = null
  await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, NAMESPACE)
});

/**
 * Install a specified package using the packageManagerUtils.installPackage function. Use the specified release name and namespace.
 *
 * @param {string} componentPackage - The name of the package to install.
 * @param {string} releaseName - The name of the release name.
 * @param {string} namespace - The name of the namespace.
 */
When('I install the {string} package as release {string} into namespace {string}', async function (componentPackage, releaseName, namespace) {
  global.currentReleaseName = releaseName
  global.namespace = namespace
  await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, global.namespace)
});

/**
 * Add and update a package repository.
 */
Given('the repository {string} with URL {string} is added and updated', async function (repoName, repoURL) {
  console.log(`Checking if package repo '${repoName}' exists...`);

  // Add package repo if not present
  await packageManagerUtils.addPackageRepoIfNotExists(repoName, repoURL);

  // Update the package repo to ensure latest index
  await packageManagerUtils.updatePackageRepo(repoName);
});


/**
 * Upgrade a specified package using the packageManagerUtils.upgradePackage function. Use the specified release name.
 *
 * @param {string} componentPackage - The name of the package to upgrade.
 * @param {string} releaseName - The name of the release name.
 */
When('I upgrade the {string} package as release {string}', async function (componentPackage, releaseName) {
  global.currentReleaseName = releaseName
  await packageManagerUtils.upgradePackage(componentPackage, global.currentReleaseName, NAMESPACE)
});


/**
* Validate if a package has been installed (and install it if not) using the packageManagerUtils.installPackage function.
 *
 * @param {string} componentPackage - The name of the example component package to install.
 */
Given('an example package {string} has been installed', async function (componentPackage) {
  global.currentReleaseName = DEFAULT_RELEASE_NAME
  await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, NAMESPACE)
});

/**
 * Ensure only the specified package is installed by uninstalling all other helm packages except CTK releases,
 * then installing the named package as release ctk.
 *
 * @param {string} componentPackage - The name of the package that should be the only one installed.
 */
Given('only the {string} package is installed', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentPackage) {
  console.log('\n=== Starting Clean Installation Setup ===');
  console.log(`Ensuring only '${componentPackage}' package is installed as release 'ctk'`);
  
  try {
    // First, get a list of all installed helm releases
    console.log('Getting list of all installed helm releases...');
    const releases = packageManagerUtils.listInstalledPackages(NAMESPACE);
    
    // Uninstall all releases except those starting with 'ctk'
    for (const release of releases) {
      if (!release.name.startsWith('ctk')) {
        console.log(`Uninstalling release '${release.name}'...`);
        await packageManagerUtils.uninstallPackage(release.name, NAMESPACE);
      } else {
        console.log(`Keeping CTK release '${release.name}'`);
      }
    }
    
    // Set the global release name to ctk
    global.currentReleaseName = 'ctk';
    global.namespace = null;
    
    // Install the specified package as release 'ctk'
    console.log(`Installing '${componentPackage}' as release 'ctk'...`);
    await packageManagerUtils.installPackage(componentPackage, 'ctk', NAMESPACE);
    
    console.log(`✅ Successfully ensured only '${componentPackage}' is installed as release 'ctk'`);
    console.log('=== Clean Installation Setup Complete ===');

  } catch (error) {
    console.error(`❌ Error during clean installation setup: ${error.message}`);
    console.error('Error details:');
    console.error(`- Package: '${componentPackage}'`);
    console.error(`- Namespace: '${NAMESPACE}'`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    console.error('Possible causes:');
    console.error('- Package not found in configured repositories');
    console.error('- Helm/package manager not properly configured');
    console.error('- Insufficient permissions to install/uninstall packages');
    console.error('- Network connectivity issues to package repository');
    console.error('- Kubernetes cluster access issues');
    
    console.log('=== Clean Installation Setup Failed ===');
    throw error;
  }
});

/**
 * Installing a package from a repository.
 */
When('I install the {string} package as release {string} from the {string} repository', async function (packageName, releaseName, repoName) {
  console.log(`Installing package '${packageName}' as release '${releaseName}' from repo '${repoName}'...`);
  global.currentReleaseName = releaseName;

  // Install (or upgrade) the package from the specified repo
  await packageManagerUtils.installupgradePackageFromRepo(repoName, packageName, releaseName, NAMESPACE);
  console.log(`Successfully installed/upgraded package '${packageName}' as release '${releaseName}'.`);
});

/**
 * Wait for a specified component to have a deployment status of a specified value.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} deploymentStatus - The expected deployment status of the component.
 * @returns {Promise<void>} - A Promise that resolves when the component has the expected deployment status.
 */
When('the {string} component has a deployment status of {string}', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, deploymentStatus) {
  let componentResource = null
  var startTime = performance.now()
  var endTime

  let namespace = global.namespace || NAMESPACE;
  
  console.log(`Waiting for component '${componentName}' in namespace '${namespace}' to have deployment status '${deploymentStatus}'...`);

  // wait until the component resource is found or the timeout is reached
  while (componentResource == null) {
    componentResource = await resourceInventoryUtils.getComponentResource( componentName, namespace)
    endTime = performance.now()

    // assert that the component resource was found within the timeout
    assert.ok(endTime - startTime < COMPONENT_DEPLOY_TIMEOUT, "The Component resource should be found within " + COMPONENT_DEPLOY_TIMEOUT/1000 + " seconds")

    // check if the component deployment status is deploymentStatus
    if ((!componentResource) || (!componentResource.hasOwnProperty('status')) || (!componentResource.status.hasOwnProperty('summary/status')) || (!componentResource.status['summary/status'].hasOwnProperty('deployment_status'))) {
      componentResource = null // reset the componentResource to null so that we can try again
    } else {
      if (!(componentResource.status['summary/status']['deployment_status'] == deploymentStatus)) {
        componentResource = null // reset the componentResource to null so that we can try again
      }
    }
  }
});

/**
 * Wait for a specified component to have a deployment status of a specified value.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} deploymentStatus - The expected deployment status of the component.
 * @returns {Promise<void>} - A Promise that resolves when the component has the expected deployment status.
 */
When('the {string} component has a deployment status of {string} or {string}', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, deploymentStatus1, deploymentStatus2) {
  let componentResource = null
  var startTime = performance.now()
  var endTime

  let namespace = global.namespace || NAMESPACE;
  
  console.log(`Waiting for component '${componentName}' in namespace '${namespace}' to have deployment status '${deploymentStatus1}' or '${deploymentStatus2}'...`);

  // wait until the component resource is found or the timeout is reached
  while (componentResource == null) {
    componentResource = await resourceInventoryUtils.getComponentResource( componentName, namespace)
    endTime = performance.now()

    // assert that the component resource was found within the timeout
    assert.ok(endTime - startTime < COMPONENT_DEPLOY_TIMEOUT, "The Component resource should be found within " + COMPONENT_DEPLOY_TIMEOUT/1000 + " seconds")

    // check if the component deployment status is deploymentStatus
    if ((!componentResource) || (!componentResource.hasOwnProperty('status')) || (!componentResource.status.hasOwnProperty('summary/status')) || (!componentResource.status['summary/status'].hasOwnProperty('deployment_status'))) {
      componentResource = null // reset the componentResource to null so that we can try again
    } else {
	  deploymentStatus = componentResource.status['summary/status']['deployment_status']
      if (!(deploymentStatus == deploymentStatus1 || deploymentStatus == deploymentStatus2)) {
        componentResource = null // reset the componentResource to null so that we can try again
      }
    }
  }
  // console.log(`Component '${componentName}' in namespace '${namespace}: ` + JSON.stringify(componentResource));
});

/**
 * Check that a specified component keeps a deployment status for a number of seconds.
 * Use it after the component has reached that status, to check that it doesn't move on.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} deploymentStatus - The deployment status the component should keep.
 * @param {string} seconds - How long the component should keep the deployment status.
 * @returns {Promise<void>} - A Promise that resolves when the component kept the deployment status for the whole time.
 */
Then('the {string} component keeps a deployment status of {string} for {string} seconds', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, deploymentStatus, seconds) {
  const namespace = global.namespace || NAMESPACE;
  const durationMs = Number(seconds) * 1000;
  assert.ok(durationMs > 0 && durationMs < COMPONENT_DEPLOY_TIMEOUT, "The duration should be between 0 and " + COMPONENT_DEPLOY_TIMEOUT/1000 + " seconds");

  console.log(`Checking that component '${componentName}' in namespace '${namespace}' keeps deployment status '${deploymentStatus}' for ${seconds} seconds...`);

  const startTime = performance.now();
  while (performance.now() - startTime < durationMs) {
    const componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
    const actualStatus = componentResource?.status?.['summary/status']?.deployment_status;
    assert.strictEqual(actualStatus, deploymentStatus, `The '${componentName}' component should keep a deployment status of '${deploymentStatus}'`);
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
});

/**
 * Wait for a specified component to report a number of optional DependentAPIs (required: false)
 * that are not yet resolved, in status['summary/status'].optionalDependentAPIsPending.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} pendingCount - The expected number of pending optional DependentAPIs.
 * @returns {Promise<void>} - A Promise that resolves when the component reports the expected number.
 */
Then('the {string} component reports {string} pending optional DependentAPIs', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, pendingCount) {
  const namespace = global.namespace || NAMESPACE;
  const expected = Number(pendingCount);
  const startTime = performance.now();
  let actual;

  console.log(`Waiting for component '${componentName}' in namespace '${namespace}' to report ${pendingCount} pending optional DependentAPIs...`);

  while (true) {
    const componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
    actual = componentResource?.status?.['summary/status']?.optionalDependentAPIsPending;
    if (actual === expected) {
      return;
    }
    assert.ok(performance.now() - startTime < COMPONENT_DEPLOY_TIMEOUT, `The '${componentName}' component should report ${expected} pending optional DependentAPIs within ${COMPONENT_DEPLOY_TIMEOUT/1000} seconds (last reported: ${actual})`);
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
});

/**
 * Upgrade a specified package using using the packageManagerUtils.upgradePackage function
 *
 * @param {string} componentPackage - The name of the package to upgrade.
 * @returns {void}
 */
When('I upgrade the {string} package', async function (componentPackage) {
  await packageManagerUtils.upgradePackage(componentPackage,   global.currentReleaseName, NAMESPACE)
});

/**
 * Wait for a specified version of a component to be available and assert that it was found within a specified timeout.
 *
 * @param {string} ComponentSpecVersion - The version of the component to check.
 * @param {string} componentName - The name of the component to check.
 * @returns {Promise<void>} - A Promise that resolves when the component is available.
 */
Then('I can query the {string} spec version of the {string} component', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (ComponentSpecVersion, componentName) {
  var startTime = performance.now()
  var endTime
  let componentResource = null
  while (componentResource == null) {
    componentResource = await resourceInventoryUtils.getComponentResourceByVersion(componentName, ComponentSpecVersion, NAMESPACE)
    endTime = performance.now()
    // assert that the Component resource was found within COMPONENT_DEPLOY_TIMEOUT seconds
    assert.ok(endTime - startTime < COMPONENT_DEPLOY_TIMEOUT, "The component should be found within " + COMPONENT_DEPLOY_TIMEOUT + " seconds")
  }
  assert.ok(componentResource, "The component resource should be found")
  assert.ok(componentResource.hasOwnProperty('spec'), "The component resource should be found with a spec property")
});

/**
 * Uninstall the specified package.
 *
 * @param {string} releaseName - The release name of the package to be uninstalled.
 */
Given('the release {string} is not installed', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (releaseName) {
  await packageManagerUtils.uninstallPackage(releaseName, NAMESPACE)
});

/**
 * Uninstall the specified package.
 *
 * @param {string} releaseName - The release name of the package to be uninstalled.
 */
Given('the release {string} is uninstalled', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (releaseName) {
  await packageManagerUtils.uninstallPackage(releaseName, NAMESPACE)
});

/**
 * Uninstall the specified package for the given release, so it ends up uninstalled.
 *
 * @param {string} releaseName - The release name to uninstall.
 */
Given('I uninstall the release {string}', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (releaseName) {
  console.log(`Uninstalling release '${releaseName}'...`);
  await packageManagerUtils.uninstallPackage(releaseName, NAMESPACE);
});

/**
 * Uninstall the specified package for the given release and namespace, so it ends up uninstalled.
 *
 * @param {string} releaseName - The release name to uninstall.
 * @param {string} namespace - The name of the namespace.
 */
Given('I uninstall the release {string} from namespace {string}', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (releaseName, namespace) {
  console.log(`Uninstalling release '${releaseName}' from namespace '${namespace}'...`);
  await packageManagerUtils.uninstallPackage(releaseName, namespace);
});
/**
 * Specified component need to have a deployment status of 'Complete' for the given release.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} deploymentStatus - The expected deployment status of the component.
 * @returns {Promise<void>} - A Promise that resolves if the component is 'Complete', or throws if not.
 */
Given('the {string} component has a deployment status of {string} for the {string} release', {timeout : COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, deploymentStatus, releaseName) {
  let componentResource = null
  var startTime = performance.now()
  var endTime

  // wait until the component resource is found or the timeout is reached
  while (componentResource == null) {
    componentResource = await resourceInventoryUtils.getComponentResource(componentName, NAMESPACE)
    // Logs for componentResource for debugging purpose 
    // console.log('Current componentResource:', JSON.stringify(componentResource, null, 2));

    endTime = performance.now()

    // assert that the component resource was found within the timeout
    assert.ok(endTime - startTime < COMPONENT_DEPLOY_TIMEOUT, "The Component resource should be found within " + COMPONENT_DEPLOY_TIMEOUT/1000 + " seconds")

    // check if the component deployment status is deploymentStatus
    if ((!componentResource) || (!componentResource.hasOwnProperty('status')) || (!componentResource.status.hasOwnProperty('summary/status')) || (!componentResource.status['summary/status'].hasOwnProperty('deployment_status'))) {
      componentResource = null // reset the componentResource to null so that we can try again
    } else {
      if (!(componentResource.status['summary/status']['deployment_status'] == deploymentStatus)) {
        componentResource = null // reset the componentResource to null so that we can try again
      }
    }
  }
});

/**
 * Wait until an uninstalled release has gone from the namespace: no Component, Pod or
 * PersistentVolumeClaim whose name starts with '<release name>-' is left. Helm returns from
 * an uninstall before the pods and volumes have terminated, and installing the same release
 * again while they are still terminating can leave the new pods unready.
 *
 * @param {string} releaseName - The release name that was uninstalled.
 */
Given('the {string} release has finished uninstalling', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (releaseName) {
  const startTime = performance.now()
  let remaining = await resourceInventoryUtils.getReleaseResources(releaseName, NAMESPACE)
  while (remaining.length > 0) {
    assert.ok(performance.now() - startTime < UNINSTALL_TIMEOUT, `The '${releaseName}' release should be removed within ${UNINSTALL_TIMEOUT / 1000} seconds, but these are left: ${remaining.join(', ')}`)
    console.log(`Waiting for the '${releaseName}' release to finish uninstalling: ${remaining.join(', ')}`)
    await new Promise((resolve) => setTimeout(resolve, 5000))
    remaining = await resourceInventoryUtils.getReleaseResources(releaseName, NAMESPACE)
  }
  console.log(`The '${releaseName}' release has finished uninstalling (${Math.round((performance.now() - startTime) / 1000)} seconds)`)
});

/**
 * Wait for the operator to process the uninstallation of component.
 */
When('the canvas operator process the uninstallation of components and exposedapis',
  async function () {
    console.log('Delay for the canvas operator to perform clean up...');
    await new Promise((resolve) => setTimeout(resolve, 5000));
  }
);

/**
 * Checks that a specified component resource does not exist after a given release has been uninstalled.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} releaseName - The release name from which the component was uninstalled.
 */
Then('I should not see the {string} component after {string} release uninstall',
  async function (componentName, releaseName) {
    const compName = `${releaseName}-${componentName}`;

    // Attempt to fetch the component resource
    const componentResource = await resourceInventoryUtils.getComponentResource(compName, NAMESPACE);

    if (componentResource) {
      console.error(`Failure: Component "${compName}" still exists in namespace "${NAMESPACE}".`);
      throw new Error(`Component "${compName}" still exists in namespace "${NAMESPACE}" but should have been removed by canvas`);
    }

    console.log(`Success: No component found with the name "${compName}".`);
});

/**
 * Checks that a specified component resource does not exist after a given release and namespace has been uninstalled.
 *
 * @param {string} componentName - The name of the component to check.
 * @param {string} releaseName - The release name from which the component was uninstalled.
 * @param {string} namespace - The name of the namespace from which the component was uninstalled. 
 */
Then('I should not see the {string} component after {string} release uninstall from namespace {string}',
  async function (componentName, releaseName, namespace) {
    const compName = `${releaseName}-${componentName}`;

    // Attempt to fetch the component resource
    const componentResource = await resourceInventoryUtils.getComponentResource(compName, namespace);

    if (componentResource) {
      console.error(`Failure: Component "${compName}" still exists in namespace "${namespace}".`);
      throw new Error(`Component "${compName}" still exists in namespace "${namespace}" but should have been removed by canvas`);
    }

    console.log(`Success: No component found with the name "${compName}" in namespace "${namespace}".`);
});

/**
 * Code executed before each scenario.
 */
Before(async function (scenario) {
  console.log('\n\n============================================================================')
  console.log(`Feature:    ${scenario.gherkinDocument.feature.name}`);
  console.log(`Tags:       ${scenario.pickle.tags.map(tag => tag.name).join(', ')}`);
  console.log(`Scenario:   ${scenario.pickle.name}`);


  if (DEBUG_LOGS) {
    console.log('\n============================================================================')
    const scenarioName = scenario.pickle.name;
    console.log(`Running scenario: ${scenarioName}`);
    console.log('Scenario started at: ' + new Date().toISOString())
  }
});

/**
 * Code executed After each scenario
 * Optionally Uninstall the package associated with the release name and namespace.
 * Optionally Log the Canvas controller
 */
After({timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (scenario) {
  
  if (CLEANUP_PACKAGE) {
    await packageManagerUtils.uninstallPackage(  global.currentReleaseName, NAMESPACE)   
  }

  if (DEBUG_LOGS) {
    console.log()
    console.log('Scenario status: ' + scenario.result.status)
    if (true) { //(scenario.result.status === 'FAILED') {
      console.log('------------------------------------------------------------------')
      console.log('Controller logs:')
      try {
        console.log()
        console.log('==================================================================')
        console.log('Operator logs for : component-operator')
        console.log(await resourceInventoryUtils.getOperatorLogs('component-operator', null))  
        console.log()
        console.log('==================================================================')
        console.log('Operator logs for : api-operator-istio')
        console.log(await resourceInventoryUtils.getOperatorLogs('api-operator-istio', null))  
        console.log()
        console.log('==================================================================')
        console.log('Operator logs for : identityconfig-operator-keycloak, identityconfig-operator-keycloak')
        console.log(await resourceInventoryUtils.getOperatorLogs('identityconfig-operator-keycloak', 'identityconfig-operator-keycloak'))  
        console.log()
        console.log('==================================================================')
        console.log('Operator logs for : dependent-api-simple-operator', null)
        console.log(await resourceInventoryUtils.getOperatorLogs('canvas-depapi-op'))  
      } catch (error) {
        console.log('Error getting operator logs: ' + error)
      }
      console.log('------------------------------------------------------------------')
    } 
    console.log()
    console.log('Scenario ended at: ' + new Date().toISOString())
  }

});

/**
 * Verify the given package includes a component that has a specific ExposedAPI by name in a specific segment.
 *
 * @param {string} componentPackage - The name of the example package.
 * @param {string} apiName - The name of the ExposedAPI to find.
 * @param {string} componentSegmentName - The name of the component segment.
 * @returns {Promise<void>} - A Promise that resolves when the verification is complete.
 */
Given('An example package {string} with a {string} ExposedAPI in its {string} segment', async function (componentPackage, apiName, componentSegmentName) {
  console.log('\n=== Starting Package ExposedAPI by Name Verification ===');
  console.log(`Verifying package '${componentPackage}' has ExposedAPI '${apiName}' in '${componentSegmentName}' segment`);
  
  try {
    this.componentSegmentName = componentSegmentName;
    const exposedAPIs = packageManagerUtils.getExposedAPIsFromPackage(componentPackage, 'ctk', componentSegmentName);
    console.log(`Found ExposedAPIs in '${componentSegmentName}':`, JSON.stringify(exposedAPIs, null, 2));

    // Find the specific API by name
    foundAPI = null;
    for (const api of exposedAPIs) {
      // get name from api
      const exposedapiName = api['name'];
      console.log(`Checking ExposedAPI: ${exposedapiName}`);
      if (exposedapiName === apiName) {
        foundAPI = api;
        console.log(`✅ Found ExposedAPI '${apiName}' in '${componentSegmentName}' segment`);
      }
    }
      
    assert.ok(foundAPI, `The '${componentSegmentName}' segment should contain ExposedAPI '${apiName}', but it was not found. Found APIs: ${exposedAPIs.map(api => api.name).join(', ')}`);

    console.log(`✅ Successfully verified ExposedAPI '${apiName}' exists in '${componentSegmentName}' segment`);
    
    if (DEBUG_LOGS) {
      console.log('Found ExposedAPI:', JSON.stringify(foundAPI, null, 2));
      console.log('All ExposedAPIs:', JSON.stringify(exposedAPIs, null, 2));
    }
    
    console.log('=== Package ExposedAPI by Name Verification Complete ===');

  } catch (error) {
    console.error(`❌ Error during package ExposedAPI by name verification: ${error.message}`);
    console.error('Error details:');
    console.error(`- Package: '${componentPackage}'`);
    console.error(`- Expected ExposedAPI: '${apiName}'`);
    console.error(`- Component segment: '${componentSegmentName}'`);
    console.error(`- Error type: ${error.constructor.name}`);
    
    console.error('Possible causes:');
    console.error('- Package does not exist or is not accessible');
    console.error('- Component segment not found in package');
    console.error(`- ExposedAPI '${apiName}' not defined in '${componentSegmentName}' segment`);
    console.error('- ExposedAPI definitions missing or malformed in package');
    console.error('- Package manager utility configuration issue');
    
    console.log('=== Package ExposedAPI by Name Verification Failed ===');
    throw error;
  }
});

/**
 * Install a specified package using the packageManagerUtils.installPackage function. Use the specified release name.
 * This is similar to "I install the {string} package as release {string}" but with different wording.
 *
 * @param {string} componentPackage - The name of the package to install.
 * @param {string} releaseName - The name of the release name.
 */
When('I install the {string} package with release name {string}', async function (componentPackage, releaseName) {
  console.log(`\n=== Installing Package with Release Name ===`);
  console.log(`Installing package '${componentPackage}' with release name '${releaseName}'`);
  
  global.currentReleaseName = releaseName;
  global.namespace = null;
  
  try {
    await packageManagerUtils.installPackage(componentPackage, global.currentReleaseName, NAMESPACE);
    console.log(`✅ Successfully installed package '${componentPackage}' with release name '${releaseName}'`);
  } catch (error) {
    console.error(`❌ Failed to install package '${componentPackage}' with release name '${releaseName}': ${error.message}`);
    throw error;
  }
});

/**
 * The status entries in which earlier Canvas versions kept a copy of the status of a Component's
 * sub-resources. Each sub-resource now reports its own status, so the Component status holds only
 * its overall deployment status and the number of pending optional DependentAPIs (issue #725).
 */
const SUB_RESOURCE_STATUS_KEYS = [
  'coreAPIs', 'managementAPIs', 'securityAPIs',
  'coreDependentAPIs', 'managementDependentAPIs', 'securityDependentAPIs',
  'securitySecretsManagement', 'identityConfig',
  'publishedEvents', 'subscribedEvents'
];

/**
 * Check that the status of a Component holds its overall deployment status and no copy of the
 * status of its sub-resources (ExposedAPIs, DependentAPIs, IdentityConfig, SecretsManagement,
 * events), which report their own status.
 *
 * @param {string} componentName - The name of the Component.
 */
Then('the {string} component status should not repeat the status of its sub-resources', async function (componentName) {
  const namespace = global.namespace || NAMESPACE;
  const componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
  assert.ok(componentResource, `The '${componentName}' component should exist in namespace '${namespace}'`);

  const status = componentResource.status || {};
  const deploymentStatus = status['summary/status'] && status['summary/status'].deployment_status;
  assert.ok(deploymentStatus, `The '${componentName}' component status should have a summary/status.deployment_status`);

  const repeated = SUB_RESOURCE_STATUS_KEYS.filter(key => Object.prototype.hasOwnProperty.call(status, key));
  assert.deepStrictEqual(repeated, [], `The '${componentName}' component status should not repeat the status of its sub-resources, but has: ${repeated.join(', ')}`);
});

/**
 * Wait until every sub-resource labelled for a Component (ExposedAPIs, DependentAPIs, IdentityConfig,
 * SecretsManagement) has an owner reference to the Component, including those packaged separately in
 * the component's package. The owner reference lets Kubernetes delete them with the Component.
 *
 * @param {string} componentName - The name of the Component.
 */
Then('the sub-resources of the {string} component should be owned by the component', {timeout: COMPONENT_DEPLOY_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName) {
  const namespace = global.namespace || NAMESPACE;
  const startTime = performance.now();
  let notOwned = null;
  let subResources = [];
  while (notOwned === null || notOwned.length > 0) {
    if (notOwned !== null) {
      assert.ok(performance.now() - startTime < COMPONENT_DEPLOY_TIMEOUT, `The sub-resources of the '${componentName}' component should be owned by it within ${COMPONENT_DEPLOY_TIMEOUT} milliseconds, but these are not: ${notOwned.join(', ')}`);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
    const componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
    assert.ok(componentResource, `The '${componentName}' component should exist in namespace '${namespace}'`);
    subResources = await resourceInventoryUtils.getComponentSubResources(componentName, namespace);
    notOwned = subResources
      .filter(resource => !(resource.metadata.ownerReferences || []).some(owner => owner.kind === 'Component' && owner.uid === componentResource.metadata.uid))
      .map(resource => `${resource.kind}/${resource.metadata.name}`);
  }
  assert.ok(subResources.length > 0, `The '${componentName}' component should have sub-resources`);
  console.log(`✅ ${subResources.length} sub-resources are owned by the '${componentName}' component`);
});

/**
 * Delete a Component resource directly, without uninstalling its package.
 *
 * @param {string} componentName - The name of the Component.
 */
When('I delete the {string} component', async function (componentName) {
  const namespace = global.namespace || NAMESPACE;
  await resourceInventoryUtils.deleteComponentResource(componentName, namespace);
});

/**
 * Watch a Component that is being deleted until it has gone. Assert that while it remains its
 * deployment status becomes the given status, and that by the time it has gone none of its
 * sub-resources (ExposedAPIs, DependentAPIs, IdentityConfig, SecretsManagement) is left: the
 * Component is removed only once its clean-up is complete.
 *
 * @param {string} componentName - The name of the Component.
 * @param {string} deploymentStatus - The deployment status expected while it is being deleted.
 */
Then('the {string} component should have a deployment status of {string} until its sub-resources are deleted', {timeout : UNINSTALL_TIMEOUT + TIMEOUT_BUFFER}, async function (componentName, deploymentStatus) {
  const namespace = global.namespace || NAMESPACE;
  const startTime = performance.now();
  const seenStatuses = new Set();
  let componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
  while (componentResource) {
    assert.ok(performance.now() - startTime < UNINSTALL_TIMEOUT, `The '${componentName}' component should be deleted within ${UNINSTALL_TIMEOUT} milliseconds`);
    const status = componentResource.status?.['summary/status']?.deployment_status;
    if (status) seenStatuses.add(status);
    await new Promise(resolve => setTimeout(resolve, 250));
    componentResource = await resourceInventoryUtils.getComponentResource(componentName, namespace);
  }
  const remaining = (await resourceInventoryUtils.getComponentSubResources(componentName, namespace))
    .map(resource => `${resource.kind}/${resource.metadata.name}`);
  assert.deepStrictEqual(remaining, [], `The '${componentName}' component should be removed only after its sub-resources, but these remain: ${remaining.join(', ')}`);
  assert.ok(seenStatuses.has(deploymentStatus), `The '${componentName}' component should have a deployment status of '${deploymentStatus}' while it was being deleted, but had: ${[...seenStatuses].join(', ')}`);
  console.log(`✅ The '${componentName}' component was '${deploymentStatus}' and was removed after its sub-resources`);
});
