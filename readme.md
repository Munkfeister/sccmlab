## RabbitMQ
kubectl create secret generic rabbitmq-credentials \
  --namespace metrics \
  --from-literal=username=metrics \
  --from-literal=password="$(openssl rand -hex 32)" \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl get secret rabbitmq-credentials -n metrics
kubectl apply -f rabbitmq-pvc.yaml
kubectl apply -f rabbitmq.yaml

## GitLab Pull secret
kubectl create secret docker-registry gitlab-registry \
  --namespace metrics \
  --docker-server=registry.gitlab.com \
  --docker-username=YOUR_DEPLOY_TOKEN_USERNAME \
  --docker-password=YOUR_DEPLOY_TOKEN