# OCI A1 launcher

A free GitHub Actions workflow that attempts a direct `VM.Standard.A1.Flex`
launch on a **2 OCPU / 12 GB / 200 GB boot volume** instance. It uses the
original gist's direct-launch approach: one availability domain per run, no
capacity-report pre-check, and quiet retry on capacity or rate-limit errors.

The workflow runs every five minutes and can also be started manually.

## Why public?

GitHub Actions minutes are unlimited for standard runners in **public repositories**.
A private repository with this schedule would not stay within the GitHub Free 2,000
minute monthly allowance.

**Do not put secrets in this repository.** All values are supplied through GitHub
Actions secrets and repository variables.

## Required OCI API key

The workflow needs a permanent OCI API signing key. A temporary browser-session token
will not work because it expires.

In the OCI Console:

1. Open **Profile → My profile → API keys**.
2. Add an API key and generate a new key pair.
3. Download the private key once.
4. Note the **user OCID** and **fingerprint** shown by OCI.

Then configure this repository:

```bash
gh variable set OCI_CLI_USER --repo aliskf/oci-a1-launcher --body "ocid1.user..."
gh variable set OCI_CLI_FINGERPRINT --repo aliskf/oci-a1-launcher --body "aa:bb:cc:..."
gh secret set OCI_CLI_KEY_CONTENT --repo aliskf/oci-a1-launcher < /path/to/oci_api_key.pem
```

Never commit the private key.

## Non-secret configuration

Set these repository variables:

```bash
gh variable set OCI_CLI_TENANCY --repo aliskf/oci-a1-launcher --body "ocid1.tenancy..."
gh variable set OCI_CLI_REGION --repo aliskf/oci-a1-launcher --body "us-phoenix-1"
gh variable set OCI_COMPARTMENT_ID --repo aliskf/oci-a1-launcher --body "ocid1.tenancy..."
gh variable set OCI_SUBNET_ID --repo aliskf/oci-a1-launcher --body "ocid1.subnet..."
gh variable set OCI_IMAGE_ID --repo aliskf/oci-a1-launcher --body "ocid1.image..."
gh variable set OCI_SHAPE --repo aliskf/oci-a1-launcher --body "VM.Standard.A1.Flex"
gh variable set OCI_OCPUS --repo aliskf/oci-a1-launcher --body "2"
gh variable set OCI_MEMORY_GB --repo aliskf/oci-a1-launcher --body "12"
gh variable set OCI_BOOT_VOLUME_GB --repo aliskf/oci-a1-launcher --body "200"
gh variable set OCI_DISPLAY_NAME --repo aliskf/oci-a1-launcher --body "instance-YYYYMMDD-HHMM"
gh variable set OCI_HOSTNAME_LABEL --repo aliskf/oci-a1-launcher --body "instance-YYYYMMDD-HHMM"
gh variable set OCI_SSH_PUBLIC_KEY --repo aliskf/oci-a1-launcher < ~/.hermes/oci/ssh_authorized_keys.txt
```

The display name is also used for duplicate prevention. If an instance with that name
already exists, the workflow exits without launching another.

## Optional notification

Set a Discord/Slack-compatible webhook to receive a success message:

```bash
gh secret set NOTIFY_WEBHOOK_URL --repo aliskf/oci-a1-launcher --body "https://..."
```

### Telegram

The workflow sends a Telegram message only after an instance is created:

```bash
gh secret set TELEGRAM_BOT_TOKEN --repo aliskf/oci-a1-launcher
gh secret set TELEGRAM_CHAT_ID --repo aliskf/oci-a1-launcher --body "123456789"
```

Without a webhook or Telegram secrets, launch details are written to the workflow
run summary.

## Test manually

```bash
gh workflow run oci-a1-launch.yml --repo aliskf/oci-a1-launcher
gh run list --repo aliskf/oci-a1-launcher --workflow oci-a1-launch.yml --limit 3
```

## Limitations

- GitHub's minimum scheduled interval is **5 minutes**, and scheduled runs can be
  delayed or occasionally dropped during high load.
- Public-repository scheduled workflows are automatically disabled after **60 days
  without repository activity**. A periodic manual run or commit keeps it active.
- The capacity check is read-only and rate-limited gracefully by OCI; this workflow
  only calls `instance launch` when OCI says capacity is available.
