# Deploy do catalog-mcp no VPS

O workflow `CI` executa lint, typecheck, testes e a verificação de arquitetura.
Depois que esses passos passam em um push para `main`, o job de deploy envia o
SHA testado ao VPS. O job também pode ser iniciado manualmente em `main` pelo
GitHub Actions. Pull requests executam apenas o CI.

## Acesso do GitHub Actions

O repositório precisa do secret `CATALOG_MCP_DEPLOY_SSH_KEY`, contendo a chave
privada Ed25519 criada para o usuário restrito `catalog-mcp-deploy`. Para evitar
problemas de quebras de linha ao colar no GitHub, gere o valor recomendado com:

```bash
base64 -w0 /home/carlos-henrique/.ssh/catalog-mcp-deploy-ed25519
```

Copie a saída de uma linha inteira para o secret. O workflow também aceita a
chave OpenSSH original em múltiplas linhas. A chave pública é instalada no VPS
com `deploy/vps/bootstrap-catalog-mcp-deploy.sh`. Essa conta aceita somente
comandos de deploy e não tem acesso ao Docker nem a um shell interativo.
`.github/deploy_known_hosts` fixa a chave pública SSH do host.

## Ambiente de produção

O VPS mantém os segredos fora do repositório em
`/etc/agent-rag-doces-sonhos/catalog-mcp.env`, com modo `0600`. O arquivo deve
conter `CATALOG_MCP_BEARER_TOKEN` com pelo menos 32 caracteres e as configurações
de `deploy/vps/catalog-mcp.env.example`. A origem de catálogo atual não exige
autenticação; o deploy usa a rota pública HTTPS da API em
`https://api.doces-sonhos.otimizanegocio.com`. Isso mantém o MCP na mesma
origem de catálogo que o site e evita dependência de resolução de host entre
contêineres e a rede do VPS.

Depois de iniciar o contêiner, o deploy consulta categorias e produtos pela
origem configurada antes de atualizar a rota pública do MCP. O deploy falha se
essa leitura não funcionar.

O deploy usa um diretório separado em `/opt/agent-rag-doces-sonhos`, inicia
somente `catalog-mcp` e mantém a porta 8001 restrita a `127.0.0.1`. Após o
health check local, ele altera somente as rotas `/mcp` e `/healthz` do Nginx
para o novo serviço. O processo Node legado e as demais rotas do site não são
substituídos.

O script recusa implantar qualquer SHA que não seja o `main` atual. Isso evita
que uma execução atrasada publique um commit antigo depois que outro push já
tenha avançado a branch.

## Ativação

O job de deploy exige que o serviço `catalog-mcp` esteja presente no `compose.yml`
do commit em `main`. As alterações locais precisam ser commitadas e integradas
à branch principal para iniciar a publicação automática. Configure o secret do
GitHub antes do primeiro push de deploy para `main`.
