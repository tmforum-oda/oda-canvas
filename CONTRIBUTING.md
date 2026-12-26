# How to contribute to the ODA Canvas Accelerator

## Have you read our code of conduct?

We want the ODA Canvas Accelerator to be a welcoming community project. We have a [code of conduct](code-of-conduct.md) that we expect all participants to follow in all interactions with, or about, the project. We will take corrective action where the code of conduct is not followed.

## Can you contribute under the terms of the license?

The project is released under the Apache 2 license. Please ensure that you have all necessary permissions to contribute code under those terms.

## Is something not working as expected?

- If it's a security vulnerability, please contact us directly at [components@tmforum.org](mailto:components@tmforum.org)rather than creating an issue. We will work together to figure out when and how that vulnerability will be disclosed.
- Check the issues to see if what you're experiencing has already been reported.
- If needed, open a new issue, and give us as much information as you can about what you did, what you were expecting and what actually happened. Even better, if you know what the root of the problem is, tell us that too.

## Can you fix a bug?

- Start with an issue. If nobody has reported the bug, open one that describes it.
- Fork the repo, make your changes and then open a pull request against our repo with the fix.
- Follow the rules in [What makes a good pull request?](#what-makes-a-good-pull-request)

## What makes a good pull request?

A maintainer reviews every pull request before it's merged. These rules keep pull requests reviewable and the Canvas maintainable. They apply to everyone, whether you write the code yourself or with an AI assistant. A pull request that doesn't follow them may be sent back before it's reviewed.

Two of the rules don't apply to trivial pull requests. A pull request is **trivial** only if all it changes is documentation, comments, typos or version numbers.

| Rule | Trivial | All others |
|---|---|---|
| [1. Start with an issue](#1-start-with-an-issue) | Yes | Yes |
| [2. Make it reviewable by a human](#2-make-it-reviewable-by-a-human) | Yes | Yes |
| [3. Point the reviewer to the highest risks](#3-point-the-reviewer-to-the-highest-risks) | Yes | Yes |
| [4. Analyse the cyclomatic complexity](#4-analyse-the-cyclomatic-complexity) | No | Yes |
| [5. Update the BDD tests](#5-update-the-bdd-tests) | No | Yes |

The [pull request template](.github/pull_request_template.md) has a section for each part of the description. GitHub fills it in when you open a pull request on the web. If you use the command line, the API or an AI assistant, copy its headings into your description.

### 1. Start with an issue

Every contribution starts with an issue, even a small one. The issue is where we agree on the problem and the approach before you write the code.

Link the issue in the description. Use `Closes #123` if the pull request completes the issue, or `Part of #123` if it doesn't.

Never open a public issue for a security vulnerability. Report it as described in [Is something not working as expected?](#is-something-not-working-as-expected) and agree with us how to submit the fix.

### 2. Make it reviewable by a human

- **Cover one subject.** Leave out unrelated fixes, refactoring and reformatting.
- **Keep it small enough to read in full.** If a reviewer can't read the whole diff carefully in one sitting, split it into a series of pull requests that can each be reviewed and tested. If it can't be split, explain why.
- **Point out generated files.** List any generated or copied files, and how they were made, so that the reviewer can concentrate on the rest.
- **Understand every line.** Read the whole diff before you ask for a review. You're responsible for all of it, including code that an AI assistant wrote, and you should be able to explain it.

### 3. Point the reviewer to the highest risks

Describe the problem and the solution, then list the parts of the change that most need a careful review, highest risk first. For each one, give:

- the file and function, or the chart value
- what could go wrong, and who or what it would affect
- how you tested it, or that you didn't

Look for risks in particular in changes to CRD schemas and webhook conversion, permissions and secrets, upgrades of an existing Canvas, chart default values, deletion of resources, and code that several operators share. If the risk is low, say so and explain why.

### 4. Analyse the cyclomatic complexity

Cyclomatic complexity counts the independent paths through a function. The higher it is, the harder the function is to understand, test and change. Every pull request that isn't trivial shows how it changes the complexity of the code.

Compare the source files you change, without tests, before and after your change:

| | Before | After |
|---|---:|---:|
| Highest complexity (function name) | | |
| Functions with complexity over 10 | | |
| Average complexity per function | | |

Below the table, name each function that your change adds with a complexity over 10, or takes further over 10. Simplify it, or explain why it's better left as it is. More than 10 doesn't rule out a pull request, but it does need a reason.

If the pull request changes no functions, for example because it only changes chart values, write "No functions changed" instead of the table.

You can use any tool that measures cyclomatic complexity, as long as you use the same one for both columns, and name it. For example, [Lizard](https://github.com/terryyin/lizard) supports all the main languages in this repository. In a Bash shell, from the root of the repository, with your changes committed:

```bash
pip install lizard
git fetch https://github.com/tmforum-oda/oda-canvas main
base=$(git merge-base FETCH_HEAD HEAD)

# List the files you changed. Remove any test files from the list.
git diff --name-only --no-renames "$base" HEAD > /tmp/changed-files.txt

# After: your branch
lizard -C 10 -s cyclomatic_complexity -f /tmp/changed-files.txt

# Before: the commit your branch started from
git worktree add /tmp/canvas-before "$base"
(cd /tmp/canvas-before && lizard -C 10 -s cyclomatic_complexity -f /tmp/changed-files.txt)
git worktree remove /tmp/canvas-before
```

In the output, `CCN` is the cyclomatic complexity. The functions over 10 are listed at the end, most complex first. In the last line, `AvgCCN` is the average and `Warning cnt` is the number of functions over 10.

### 5. Update the BDD tests

The [BDD features](feature-definition-and-test-kit/README.md) specify what the Canvas does, and test it. A pull request that changes the behaviour of the Canvas includes the matching change to the features, in the same pull request:

- **New feature:** add the scenarios that specify it, and create or update its use case in the [use case library](usecase-library/README.md).
- **Changed behaviour:** update the scenarios that describe the old behaviour.
- **Bug fix:** add or extend a scenario so that it fails without the fix and passes with it.

If a pull request doesn't change behaviour, for example because it's a refactoring, say so and name the existing features that cover the code. If the BDD tests can't cover a change, explain why and say how you tested it.

In the description, list the features and scenarios that you added or changed.

## How is the Canvas released?

The ODA Canvas has **general releases** and **pre-releases** of the `canvas-oda` chart. The current general release is `canvas-oda-1.2.6`.

- **Pre-release.** Most pull requests create a new pre-release when they're merged. A pre-release uses the next version, plus a suffix of the proposer's initials and an index. For example, `canvas-oda-1.2.6-rc6` is the sixth pre-release of `1.2.6`, proposed by `rc`. Choose the next version by how much the canvas changes since the last general release: `1.2.6` for a patch, `1.3.0` for new features, or `2.0.0` for breaking changes.
- **General release.** Periodically, aiming for once a month, the maintainers run a full regression test of the latest pre-release, update the BDD badges, and release that version without a suffix, for example `canvas-oda-1.2.6`.

Each merge to `main` publishes the charts whose versions changed, through the chart releaser. It also builds release images for the components whose source changed, through the `dockerbuild-release-*` workflows. Pre-releases and general releases are published the same way. Only the version tells them apart.

### Proposing a pre-release in your pull request

1. **Work on a feature branch.** Name it `feature/...` or `odaa-...`, so that the prerelease Docker images build automatically. See [Work with Docker images](docs/developer/work-with-dockerimages.md).
2. **Version the images you change.** For each component whose source you change, increment its image version in `charts/canvas-oda/values.yaml` and set its `prereleaseSuffix`, for example to the issue number. Every push then builds a prerelease image, such as `1.1.1-issue625`.
3. **Version the charts.** Increment the version of each chart you change. Set the `canvas-oda` chart version in `charts/canvas-oda/Chart.yaml` to the next pre-release, for example `1.2.6-rc7`, and add a line to the version history comments below it:

   ```yaml
   version: 1.2.6-rc7
   # version: 1.2.6-rc7 - issue 625 - one line describing the change
   ```

4. **Check the BDD tests.** `trigger_test` runs only the BDD features your pull request affects. The **BDD test selection** comment on the pull request lists them, and explains any full run or skip. The tests must pass.
5. **Remove the image `prereleaseSuffix` values before merging.** Do it in a last commit whose message starts with `[skip tests]`. That turns the prerelease-suffix check green, and `trigger_test` skips the BDD tests for that commit, because the release images don't exist until the merge. Keep the pre-release suffix on the `canvas-oda` chart version.

After the merge, check in **Actions** that the `dockerbuild-release-*` workflows finished. The new pre-release can't pull its image versions until they have.

### Making a general release

Maintainers make a general release from `main`, aiming for once a month:

1. **Run the full regression test.** Go to **Actions > trigger_test > Run workflow** on `main`. This runs every BDD feature, including the Kong and APISIX features, each on its own cluster, and updates the BDD badges. The run must pass, or any failures must be understood and recorded as issues.
2. **Release the version.** In a pull request, set the `canvas-oda` chart version to the version without its suffix, for example `1.2.6`, and add a `# version: 1.2.6 - ...` history line that summarises the release. This needs no new images, so the PR runs only the smoke test. When it's merged, the chart releaser publishes `canvas-oda-1.2.6`.

See [Executing the tests](feature-definition-and-test-kit/Executing-tests.md) for how the BDD features are selected and run.

## Do you need a new feature?

Every contribution starts with an issue. Raise an issue describing the feature you need and how you might implement it before starting to code. Any feature that is applied to the codebase will eventually become part of the TM Forum Open Digital Architecture standard, so new features may need ratifying before implementation. We can have that discussion with you as part of the issue and nail the feature down in a way that will be acceptable to members before development work starts.

## Anything else?

Please contact us directly at [components@tmforum.org](mailto:components@tmforum.org).