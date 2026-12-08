# Deploy to Azure (Azure for Students)

This guide puts the app online with **Azure Container Apps** and a model on
**Azure OpenAI**. Everything runs in **Azure Cloud Shell** in your browser, so you
don't need to install Docker or the Azure CLI.

Time: about 30 minutes the first time.

## What it costs

- **Container Apps:** each month the first 180,000 vCPU-seconds and 360,000 GiB-seconds
  are free. With 1 vCPU and 2 GiB, that is about 50 hours of active use. The app scales to
  zero when nobody uses it, so a portfolio demo should stay inside the free amount.
- **Azure OpenAI:** you pay per token. One question uses about 1,700 input tokens and
  40 output tokens. Check your model's price on its pricing page. With a small "mini" or
  "nano" model, this is usually well under one US cent per question.
- **Azure for Students** has no credit card. If the credit runs out, services stop. You
  don't get a bill.

The app also limits question length, questions per session and questions per day, and the
model deployment gets a tokens-per-minute limit. Together these cap the cost.

## Before you start

1. Push the project to GitHub (see the main README).
2. Wait for the **Container image** workflow to finish (GitHub → your repository → Actions).
3. Make the image public, so Azure can download it:
   GitHub → your profile → **Packages** → **nz-cyber-rag** → **Package settings** →
   **Change visibility** → **Public**. The image only contains public code and public NCSC text.

## 1. Open Cloud Shell

Sign in to <https://portal.azure.com> with your university account. Select the **Cloud Shell**
icon (`>_`) at the top of the page, choose **Bash**, and choose **No storage account required**.

Set some names. Change `<your-github-username>` to your GitHub username (lower case):

```bash
RG=nzrag-rg
LOCATION=australiaeast
AOAI=nzrag-openai-$RANDOM
ENV_NAME=nzrag-env
APP=nzrag-app
IMAGE=ghcr.io/<your-github-username>/nz-cyber-rag:latest
echo "Azure OpenAI resource name: $AOAI"
```

Write down the Azure OpenAI resource name. If Cloud Shell closes, set the variables again,
and set `AOAI` to the name you wrote down.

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
resources, stop here. Some student subscriptions can't use Azure OpenAI. The other
options are pay-as-you-go Azure, the OpenAI API, or keeping the demo on your own computer.

## 4. Deploy a model (in the portal)

1. In the Azure portal, open the new Azure OpenAI resource and select **Go to Foundry portal**
   (the button name can differ slightly).
2. Go to **Deployments** → **Deploy model** → **Deploy base model**.
3. Choose a small, low-cost chat model, for example a "mini" or "nano" model. Check its
   **retirement date** and choose one that is not about to retire.
4. Set the **deployment name** to `chat`.
5. Set the deployment type to **Global Standard** (or **Standard** if Global is not offered).
6. Set the **tokens per minute** rate limit to **10K**. This is a hard limit on how fast the
   app can spend money.
7. Select **Deploy**.

## 5. Get the endpoint and key

Back in Cloud Shell:

```bash
ENDPOINT=$(az cognitiveservices account show --name $AOAI --resource-group $RG \
  --query properties.endpoint --output tsv)
KEY=$(az cognitiveservices account keys list --name $AOAI --resource-group $RG \
  --query key1 --output tsv)
echo "$ENDPOINT"
```

The key stays in Cloud Shell. Never paste it into a chat, a screenshot, a file in git or a
document. If a key is ever exposed, create a new one with
`az cognitiveservices account keys regenerate --name $AOAI --resource-group $RG --key-name key1`.

## 6. Create the container app

```bash
az extension add --name containerapp --upgrade --yes
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait

az containerapp env create --name $ENV_NAME --resource-group $RG --location $LOCATION

az containerapp create --name $APP --resource-group $RG --environment $ENV_NAME \
  --image $IMAGE --target-port 8501 --ingress external \
  --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 \
  --secrets aoai-key="$KEY" \
  --env-vars LLM_PROVIDER=azure AZURE_OPENAI_ENDPOINT="$ENDPOINT" AZURE_OPENAI_DEPLOYMENT=chat \
    AZURE_OPENAI_API_KEY=secretref:aoai-key MAX_QUESTIONS_PER_SESSION=20 MAX_QUESTIONS_PER_DAY=300 \
  --query properties.configuration.ingress.fqdn --output tsv
```

The last command prints the app's address. Open it with `https://` in front.

The key is stored as a Container Apps **secret**. The app reads it through `secretref:`, so
it does not appear in the app's settings in plain text.

The first visit after a quiet period can take 30 to 60 seconds, because the app starts
from zero. Later questions are fast.

## 7. Test it

Ask: *What does the NCSC say about multi-factor authentication?* You should get an answer
with citations and a list of sources.

To see the logs, open the container app in the portal → **Monitoring** → **Log stream**.
Each question is one JSON line with the timing, token counts and source IDs. The question
text is never logged.

## 8. Run the evaluation on Azure OpenAI (optional)

In GitHub → your repository → **Settings** → **Secrets and variables** → **Actions**, add
three repository secrets:

- `AZURE_OPENAI_ENDPOINT` (the value of `$ENDPOINT`)
- `AZURE_OPENAI_API_KEY` (copy **KEY 1** from the Azure OpenAI resource → **Keys and Endpoint**,
  and paste it straight into GitHub)
- `AZURE_OPENAI_DEPLOYMENT` = `chat`

Then go to **Actions** → **Evaluation** → **Run workflow**. One run makes about 70 model
calls. The report is saved as an artifact of the run.

## 9. Update the app after a code change

Push to `main`. When the **Container image** workflow finishes, its summary shows the new
image tag. Then run in Cloud Shell:

```bash
az containerapp update --name $APP --resource-group $RG \
  --image ghcr.io/<your-github-username>/nz-cyber-rag:<commit-sha>
```

## 10. Delete everything

This removes the app, the model and the logs:

```bash
az group delete --name $RG --yes
```

## Problems

| What you see | What to check |
|---|---|
| `RequestDisallowedByAzure` | Use a region from the list in the error message. |
| Creating Azure OpenAI fails | Your student subscription may not include Azure OpenAI. See step 3. |
| The app says it is not set up correctly | A setting is missing. Check the environment variables in step 6. |
| The app says the language model is not available | Check the endpoint, the deployment name `chat` and the key. The log stream shows the error type. |
| The container app can't download the image | Make the GitHub package public (see "Before you start"). |
