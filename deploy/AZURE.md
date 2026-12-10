# Deploy to Azure (Azure for Students)

This guide puts the app online with **Azure Container Apps** and a model on
**Azure OpenAI**. Everything runs in **Azure Cloud Shell** in your browser, so you
don't need to install Docker or the Azure CLI.

Time: about 30 minutes the first time. These steps were tested on an Azure for Students
subscription in December 2026.

## What it costs

- **Container Apps:** each month the first 180,000 vCPU-seconds and 360,000 GiB-seconds
  are free. With 1 vCPU and 2 GiB, that is about 50 hours of active use. The app scales to
  zero when nobody uses it, so a portfolio demo should stay inside the free amount.
- **Azure OpenAI:** you pay per token. One question uses about 1,700 input tokens and a few
  hundred output tokens at most. The live demo uses gpt-5.4-mini. Check the Azure OpenAI
  pricing page for its current price. At OpenAI's list price in December 2026 (US$0.75 per
  million input tokens and US$4.50 per million output tokens), one question costs about
  0.2 US cents.
- **Log Analytics:** you pay for the log data it stores. The app writes one short JSON line
  per question, so this stays very small.
- **Azure for Students** has no credit card. If the credit runs out, services stop. You
  don't get a bill.

The app also limits question length, questions per session and questions per day, and the
model deployment gets a tokens-per-minute limit. Together these cap the cost.

## Before you start

1. Push the project to GitHub (see the main README).
2. Wait for the **Container image** workflow to finish (GitHub → your repository → Actions).
   GitHub Container Registry sometimes refuses the first push of a brand-new package with
   `error from registry: denied`, although the package is created. If that happens, select
   **Re-run jobs** → **Re-run failed jobs**. The second push works.
3. Check that the image is public, so Azure can download it: GitHub → your profile →
   **Packages** → **nz-cyber-rag**. A package that a workflow creates takes the visibility of
   its repository, so it is usually public already. If it says **Private**, go to
   **Package settings** → **Change visibility** → **Public**. The image only contains public
   code and public NCSC text.

## 1. Open Cloud Shell

Sign in to <https://portal.azure.com> with your university account. Select the **Cloud Shell**
icon (`>_`) at the top of the page, choose **Bash**, and choose **No storage account required**.

If your account has more than one subscription, check which one is the default:

```bash
az account list --query "[].{name:name, state:state, default:isDefault}" --output table
az account set --subscription "Azure for Students"
```

Set some names. Change `your-github-username` to your GitHub username, in lower case:

```bash
GITHUB_USER=your-github-username
RG=nzrag-rg
LOCATION=australiaeast
AOAI=nzrag-openai-$RANDOM
ENV_NAME=nzrag-env
APP=nzrag-app
IMAGE=ghcr.io/$GITHUB_USER/nz-cyber-rag:latest
echo "Azure OpenAI resource name: $AOAI"
```

Write down the Azure OpenAI resource name.

Without a storage account, Cloud Shell forgets everything when it restarts. In a new session,
run `az account set` and the name lines again, and set `AOAI` to the name you wrote down. If you
are past step 5, run the `ENDPOINT=` and `KEY=` lines again too.

## 2. Create a resource group

```bash
az group create --name $RG --location $LOCATION
```

Student subscriptions only allow some regions. If you see `RequestDisallowedByAzure`, the
error message lists the regions you can use. Set `LOCATION` to one of them, for example the
closest one in Australia or Asia, and run the command again.

## 3. Create the Azure OpenAI resource

```bash
az cognitiveservices account create --name $AOAI --resource-group $RG \
  --location $LOCATION --kind OpenAI --sku S0 --custom-domain $AOAI --yes
```

If this step fails because your subscription is not allowed to create Azure OpenAI
resources, stop here. The other options are pay-as-you-go Azure, the OpenAI API, or keeping
the demo on your own computer.

## 4. Choose and deploy a model

List the small chat models you can deploy, with their retirement dates, and your quota for
each one:

```bash
az cognitiveservices account list-models --name $AOAI --resource-group $RG \
  --query "[?capabilities.chatCompletion=='true' && skus[?name=='GlobalStandard'] && (contains(name,'mini') || contains(name,'nano'))].{model:name, version:version, status:lifecycleStatus, retires:deprecation.inference}" \
  --output table

az cognitiveservices usage list --location $LOCATION \
  --query "[?contains(name.value,'GlobalStandard') && (contains(name.value,'mini') || contains(name.value,'nano'))].{quota:name.value, used:currentValue, limit:limit}" \
  --output table
```

Choose a model with the status `GenerallyAvailable`, a retirement date far in the future and
a quota limit above 0. In December 2026 that was `gpt-5.4-mini`, version `2026-03-17`. Its
default reasoning effort is `none`, so it answers quickly. The gpt-4.1 models were already
`Legacy`.

Deploy it with the name `chat` and a limit of 10,000 tokens per minute (`--sku-capacity 10`).
This limit is a hard cap on how fast the app can spend money:

```bash
az cognitiveservices account deployment create --name $AOAI --resource-group $RG \
  --deployment-name chat --model-name gpt-5.4-mini --model-version 2026-03-17 \
  --model-format OpenAI --sku-name GlobalStandard --sku-capacity 10 \
  --query properties.provisioningState --output tsv
```

It prints `Succeeded`. You can also deploy a model in the Foundry portal: open the resource,
select **Go to Foundry portal**, then **Deployments** → **Deploy model**.

## 5. Get the endpoint and key, and test the model

```bash
ENDPOINT=$(az cognitiveservices account show --name $AOAI --resource-group $RG \
  --query properties.endpoint --output tsv)
KEY=$(az cognitiveservices account keys list --name $AOAI --resource-group $RG \
  --query key1 --output tsv)

curl -s "${ENDPOINT}openai/v1/chat/completions" \
  -H "Content-Type: application/json" -H "api-key: $KEY" \
  -d '{"model": "chat", "messages": [{"role": "user", "content": "Reply with: Kia ora from Azure"}]}' \
  | jq '{reply: .choices[0].message.content, usage: .usage, error: .error}'
```

You should see `"reply": "Kia ora from Azure"` and `"error": null`. If you see
`DeploymentNotFound`, wait a minute and run the `curl` command again.

The `keys list` command prints a warning about secrets. The key goes into `$KEY` and is not
shown. Never paste the key into a chat, a screenshot, a file in git or a document. If a key is
ever exposed, create a new one with
`az cognitiveservices account keys regenerate --name $AOAI --resource-group $RG --key-name key1`.

## 6. Create the container app

These commands use the Container Apps commands that are built into the Azure CLI. In
December 2026, `az extension add --name containerapp` installed a preview version, which
failed to create its own Log Analytics workspace (`Operation returned an invalid status
'Not Found'`). Creating the workspace first avoids that problem.

```bash
az extension remove --name containerapp 2>/dev/null
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait

LAW=nzrag-logs
az monitor log-analytics workspace create --resource-group $RG --workspace-name $LAW \
  --location $LOCATION --query provisioningState --output tsv
LAW_ID=$(az monitor log-analytics workspace show --resource-group $RG --workspace-name $LAW \
  --query customerId --output tsv)
LAW_KEY=$(az monitor log-analytics workspace get-shared-keys --resource-group $RG \
  --workspace-name $LAW --query primarySharedKey --output tsv)

az containerapp env create --name $ENV_NAME --resource-group $RG --location $LOCATION \
  --logs-destination log-analytics --logs-workspace-id $LAW_ID --logs-workspace-key $LAW_KEY \
  --query properties.provisioningState --output tsv

az containerapp create --name $APP --resource-group $RG --environment $ENV_NAME \
  --image $IMAGE --target-port 8501 --ingress external \
  --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 \
  --secrets aoai-key="$KEY" \
  --env-vars LLM_PROVIDER=azure AZURE_OPENAI_ENDPOINT="$ENDPOINT" AZURE_OPENAI_DEPLOYMENT=chat \
    AZURE_OPENAI_API_KEY=secretref:aoai-key MAX_QUESTIONS_PER_SESSION=20 MAX_QUESTIONS_PER_DAY=300 \
  --query properties.configuration.ingress.fqdn --output tsv
```

The environment takes a few minutes. The last command prints the app's address. Open it with
`https://` in front.

The key is stored as a Container Apps **secret**. The app reads it through `secretref:`, so
it does not appear in the app's settings in plain text.

The first visit after a quiet period can take a minute, because the app starts from zero.
Later questions are fast.

## 7. Test it

- Ask *What does the NCSC say about multi-factor authentication?* You should get an answer
  with citations and a list of sources. With gpt-5.4-mini it took about 2 seconds.
- Ask *What is the capital of France?* The app should say it can't find this in the NCSC
  guidance, and list no sources.

To see the logs, open the container app in the portal → **Monitoring** → **Log stream**.
Each question is one JSON line with the timing, token counts and source IDs. The question
text is never logged.

## 8. Run the evaluation on Azure OpenAI (optional)

In GitHub → your repository → **Settings** → **Secrets and variables** → **Actions**, add
three repository secrets on the **Secrets** tab:

- `AZURE_OPENAI_ENDPOINT` (the value of `$ENDPOINT`)
- `AZURE_OPENAI_API_KEY` (copy **KEY 1** from the Azure OpenAI resource → **Keys and Endpoint**,
  and paste it straight into GitHub)
- `AZURE_OPENAI_DEPLOYMENT` = `chat`

Then go to **Actions** → **Evaluation** → **Run workflow**. One run makes about 70 model
calls, which costs about 15 US cents at that price. The run fails if the pass rate is
below the minimum, but the report is saved either way. Download it from **Artifacts** at the
bottom of the run page.

With a limit of 10,000 tokens per minute, a run takes about 12 minutes. After the first few
calls the limit is reached, and the OpenAI SDK waits and retries. Those waits are included in
the response times in the report. One question in the app takes about 2 seconds.

## 9. Update the app after a code change

Push to `main`. When the **Container image** workflow finishes, its summary shows the new
image tag (the full commit SHA). Then run in Cloud Shell:

```bash
TAG=paste-the-commit-sha-here
az containerapp update --name $APP --resource-group $RG \
  --image ghcr.io/$GITHUB_USER/nz-cyber-rag:$TAG
```

The revision name may stay the same (for example `nzrag-app--latest`), so check the image
instead. The active revision should end with your new tag:

```bash
az containerapp revision list --name $APP --resource-group $RG \
  --query "[].{name:name, active:properties.active, state:properties.runningState, image:properties.template.containers[0].image}" \
  --output table
```

## 10. Delete everything

This removes the app, the model and the logs:

```bash
az group delete --name $RG --yes
```

## Problems

| What you see | What to check |
|---|---|
| `error from registry: denied` when the workflow pushes the image | If the package is new, re-run the failed job. If it still fails, open the package → **Package settings** → **Manage Actions access** and give the repository the **Write** role. |
| `RequestDisallowedByAzure` | Use a region from the list in the error message. |
| Creating Azure OpenAI fails | Your student subscription may not include Azure OpenAI. See step 3. |
| `DeploymentNotFound` just after deploying the model | Wait a minute and try again. |
| `Operation returned an invalid status 'Not Found'` when creating the environment | Remove the `containerapp` extension and create the Log Analytics workspace first, as in step 6. |
| A command says a variable is empty, or a name is wrong | Cloud Shell restarted. Set the names again (step 1). |
| The app says it is not set up correctly | A setting is missing. Check the environment variables in step 6. |
| The app says the safety filter blocked a question | Azure OpenAI's content filter rejected the request, often because it looked like a prompt attack. Ask in different words. |
| The app says the language model is not available | Check the endpoint, the deployment name `chat` and the key. The log stream shows the error type. |
| The container app can't download the image | Make the GitHub package public (see "Before you start"). |
