# SentinelGate Kubernetes Deployment

Production Kubernetes manifests for deploying SentinelGate with persistent SQLite WAL storage, non-root security contexts, and sub-second health probes.

## Quickstart

### 1. Configure Secrets

Copy the secret template and fill in your upstream API keys:

```bash
cp deploy/kubernetes/secret.yaml.example deploy/kubernetes/secret.yaml
# Edit secret.yaml with your tokens
kubectl apply -f deploy/kubernetes/secret.yaml
```

### 2. Deploy with Kustomize

Deploy the entire stack (namespace, configmap, PVC, deployment, service) in one command:

```bash
kubectl apply -k deploy/kubernetes/
```

### 3. Verify Pod & Health Probes

```bash
kubectl get pods -n sentinelgate
kubectl logs -n sentinelgate -l app.kubernetes.io/name=sentinelgate -f
```

### 4. Connect to Gateway

Forward port 8000 locally:

```bash
kubectl port-forward svc/sentinelgate -n sentinelgate 8000:8000
```

Verify readiness:

```bash
curl http://localhost:8000/health/ready
```
