# Runtime IAM and worker ingress

- **F-080.** The product API looks up accounts and issues verification links. The reset worker and the API fallback both check the account by email before requesting a reset link. Give the two product runtime accounts only `firebaseauth.users.get` and `firebaseauth.users.sendEmail` through a project-local custom role when Resend is enabled. [Identity Platform API permissions](https://docs.cloud.google.com/identity-platform/docs/access-control) · [Custom-role support](https://docs.cloud.google.com/iam/docs/custom-roles-permissions-support#firebaseauth)
- **F-149.** Both API runtimes use their existing service-account credentials to request Cloud Storage V4 signatures. Give each account only `iam.serviceAccounts.signBlob` on its own service-account resource. Terraform moves the old binding and creates its replacement before removing the old grant. The self-scoped signing permission can still sign JWT bytes. [Cloud Storage signing permissions](https://docs.cloud.google.com/storage/docs/access-control/signing-urls-with-helpers) · [Service-account authentication permissions](https://docs.cloud.google.com/iam/docs/service-account-permissions)
- **F-150.** Both private workers use internal Cloud Run ingress. Their same-project Cloud Tasks queues and Cloud Scheduler jobs use the default `run.app` URL with the existing dedicated invoker and OIDC audience. [Cloud Run ingress](https://docs.cloud.google.com/run/docs/securing/ingress)

The product and eval infrastructure CI jobs exercise the permission sets, IAM principals, ingress, task targeting and scheduler OIDC configuration with mocked Google providers. Local Terraform validation uses the locked providers with the backend disabled.

## Owner checks after the infrastructure rollout

- Use a synthetic product account to confirm verification emails, queued resets and the disabled-account path.
- Confirm a signed upload in both environments and a signed recording download in the product. Check the effective API IAM and the signer account after the replacement bindings propagate.
- Verify successful same-project Cloud Tasks step delivery and scheduled sweeps in both environments, and confirm that an external request is rejected before reaching the worker.
