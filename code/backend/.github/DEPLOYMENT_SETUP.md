# GitHub Actions Deployment Setup

## Required GitHub Secrets

Configure these secrets in your GitHub repository settings:
**Settings → Secrets and variables → Actions → New repository secret**

### Secrets to add:

1. **PROD_HOST**
   - Description: Production server hostname or IP address
   - Example: `123.45.67.89` or `your-server.com`

2. **PROD_USER**
   - Description: SSH username on production server
   - Example: `wsbetswatch`

3. **PROD_SSH_KEY**
   - Description: Private SSH key for authentication
   - Generate on your local machine:
     ```bash
     ssh-keygen -t ed25519 -C "github-actions-deploy" -f ~/.ssh/github_actions_deploy
     ```
   - Copy the **private key** content:
     ```bash
     cat ~/.ssh/github_actions_deploy
     ```
   - Add the **public key** to the server:
     ```bash
     ssh-copy-id -i ~/.ssh/github_actions_deploy.pub wsbetswatch@your-server
     ```

4. **GITHUB_TOKEN** (for backend repository)
   - Description: Personal Access Token for pulling from wsbetswatch-backend repo
   - Create at: https://github.com/settings/tokens
   - Required scopes: `repo` (Full control of private repositories)
   - Copy the token and add it as a secret

5. **PROD_SSH_PORT** (optional)
   - Description: SSH port if different from 22
   - Default: 22

## Workflow Trigger

The deployment workflow triggers automatically when:
- Push to `main` branch
- Changes in `code/backend/**` directory

## Manual Testing

Test SSH connection from your local machine:
```bash
ssh -i ~/.ssh/github_actions_deploy wsbetswatch@your-server "cd /home/wsbetswatch/wsbetswatch_app/src && git pull https://TOKEN@github.com/andreas-schwab-swx/wsbetswatch-backend.git"
```

Replace `TOKEN` with your GitHub Personal Access Token.
