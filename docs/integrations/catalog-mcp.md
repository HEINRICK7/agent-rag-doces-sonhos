# Servidor MCP remoto do catálogo

Status: **implementado e testado localmente com o cliente MCP oficial; validação
na API real, publicação e cadastro no Otimiza CRM continuam pendentes**.

## Arquitetura e fonte

```text
Agente do Otimiza CRM
        │ HTTPS + Authorization: Bearer
        ▼
Proxy TLS (endereço público; encaminha para 127.0.0.1:8001)
        │
        ▼
Servidor MCP separado — /mcp (Streamable HTTP, JSON)
        │
        ├── casos de uso de consulta + contrato CatalogReader
        └── ProductApiCatalogReader
                    │ cliente HTTP existente, timeout/retry/correlation ID
                    ▼
             API de catálogo configurada no servidor
```

As respostas consultam diretamente a API externa em cada chamada. O MCP não
abre PostgreSQL, Redis ou MinIO, não executa sincronização e não usa dados
locais como fallback. Essa escolha mantém preço e descrição vinculados a uma
leitura atual da fonte e evita apresentar silenciosamente um preço antigo como
atual. Se a API falhar, a ferramenta retorna um erro identificável.

O prazo padrão de cada chamada MCP é 45 segundos. Ele cobre os até três
timeouts de 10 segundos configurados para a API externa e os atrasos entre
tentativas. Se esse prazo terminar, a ferramenta retorna `CATALOG_QUERY_TIMEOUT`.

O adaptador reutiliza o `ProductApiClient`, o mapper e os casos de uso de
normalização/construção do domínio. A aplicação depende da porta
`CatalogReader`; a camada MCP não entra no domínio. Uma única instância aceita
um token de serviço e oferece apenas operações de leitura do catálogo. O
processo cria um cliente HTTP e um runtime na inicialização ASGI, compartilha o
pool entre requisições MCP e fecha o cliente no desligamento.

O contrato da API de origem foi verificado no código-fonte local, mas a API em
execução não foi consultada nesta implementação. O modo MCP exige a lista direta
confirmada (`EXTERNAL_API_PAGINATION_MODE=none`) e rejeita a inicialização se
outra paginação estiver configurada. A resposta de produtos é limitada por
`EXTERNAL_API_MAX_RESPONSE_BYTES` antes de ser interpretada e por
`CATALOG_MCP_MAX_SOURCE_PRODUCTS` antes de ser filtrada/paginada.
O cliente solicita respostas sem compressão para aplicar o limite de bytes e
recusa respostas comprimidas. O MCP não segue redirects HTTP da origem
configurada, portanto uma resposta da API não redireciona esse leitor a outro
host.

## Endpoint e ferramentas

- Streamable HTTP JSON: `https://<host-publico>/mcp`.
- Liveness: `GET https://<host-publico>/healthz`; não testa a API de catálogo.
- SSE legado não está habilitado.
- Todas as chamadas MCP exigem `Authorization: Bearer <token>`.
- Os erros de ferramenta incluem códigos estáveis como
  `SEARCH_CRITERIA_REQUIRED`, `PRODUCT_NOT_FOUND`, `CATALOG_QUERY_TIMEOUT` e
  `CATALOG_SOURCE_UNAVAILABLE`.

| Ferramenta | Entrada | Semântica |
| --- | --- | --- |
| `listar_categorias` | `limit` opcional (100 padrão, máximo configurado 200; pode ser ajustado até 1.000), `offset` (0 padrão, máximo 100.000) | Apenas categorias ativas; retorna IDs externos, total e paginação da lista completa da origem. |
| `buscar_produtos` | `query`, `category_id`, `subcategory_id` opcionais; exige pelo menos um. `limit` (10 padrão, máximo 50), `offset` | IDs externos são strings opacas de até 128 caracteres, sem espaços e com caracteres seguros de segmento. Subcategoria exige categoria e sua relação é validada. A página é aplicada à resposta completa da origem; `has_more` é exato para essa resposta, sem paginação nativa na API. |
| `detalhes_produto` | `product_id` string externa | Consulta somente produto ativo. Ausente/inativo retorna `PRODUCT_NOT_FOUND`. |

As três ferramentas declaram `readOnlyHint=true` e não há operações de escrita
registradas no servidor. Também declaram `openWorldHint=true`, porque consultam
uma API externa. A anotação MCP é informativa; a garantia de leitura vem de o
servidor só implementar rotas GET e não expor comandos genéricos.

Preços são strings decimais por opção comercial, sem arredondamento no
transporte. `currency` é `null` quando a origem não a envia. A atividade do
cadastro não comprova estoque: `availability` é `unknown` quando a origem não
envia quantidade. A origem atual não fornece dados confiáveis de alergênicos;
as respostas sempre indicam `allergen_information="not_provided"`. Não use
descrições comerciais para confirmar segurança alimentar.

Imagens da origem com URL HTTP(S) absoluta são preservadas. O MCP resolve
caminhos relativos `/imagens/...` contra o site público Doces & Sonhos e os
demais caminhos relativos contra a origem da API. O host do site pode ser
ajustado por `CATALOG_MCP_IMAGE_SITE_BASE_URL`.

O ID público é sempre o ID externo. O UUID interno criado ao mapear o agregado
não sai da ferramenta. Como os dados vêm da API ao vivo, `source` é
`external_api`, `source_checked_at` marca a resposta atual e `last_synced_at` é
`null`.

A busca da origem é insensível a maiúsculas/minúsculas. Não há normalização de
acentos confirmada; por isso, variações como `milho`/`milhó` não têm garantia de
equivalência. Buscas sem resultados retornam `items: []`.

## Configuração local

Use Python 3.12 ou superior. Na raiz do projeto:

```bash
cp .env.example .env
python3.12 -m venv .venv
source .venv/bin/activate
make install
```

Gere um token aleatório e coloque a saída diretamente no arquivo `.env`:

```bash
openssl rand -hex 32
```

O valor ilustrativo de `CATALOG_MCP_BEARER_TOKEN` em `.env.example` é somente
para desenvolvimento e deve ser substituído. Não versione `.env`. Em produção,
injete o token por um gerenciador de segredos ou variável protegida, e planeje a
rotação junto com o token cadastrado no CRM.

Defina também a URL alcançável da API de catálogo. No host local, use
`EXTERNAL_API_BASE_URL=http://localhost:3002`. Para o serviço em Compose, use
`EXTERNAL_API_DOCKER_BASE_URL=http://host.docker.internal:3002` se a API estiver
no host. Se a origem exigir autenticação, configure
`EXTERNAL_API_AUTH_MODE` e `EXTERNAL_API_TOKEN` no servidor; esses dados são
independentes do token MCP.

Para executar localmente, `make run-mcp` inicia o servidor em
`127.0.0.1:8001`. Teste liveness com:

```bash
curl -i http://127.0.0.1:8001/healthz
```

## Descoberta e chamada com o cliente MCP oficial

Instale as dependências do projeto; `requirements.txt` fixa o SDK Python oficial
`mcp==1.30.0`. O repositório não tinha um arquivo de lock separado: as
dependências diretas já são fixadas em `requirements.txt` e
`requirements-dev.txt` referencia esse arquivo.

O teste de protocolo executável usa o cliente oficial em Streamable HTTP:

```bash
python -m unittest tests.integration.catalog.test_catalog_mcp
```

Para consultar um endpoint local ou publicado, use este exemplo no ambiente que
tenha o SDK instalado. Defina `CATALOG_MCP_BEARER_TOKEN` no ambiente do
terminal; não cole o token em um arquivo compartilhado:

```python
import asyncio
import os

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    headers = {"Authorization": f"Bearer {os.environ['CATALOG_MCP_BEARER_TOKEN']}"}
    async with httpx.AsyncClient(headers=headers) as http_client:
        async with streamable_http_client(
            "http://127.0.0.1:8001/mcp",
            http_client=http_client,
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = await session.list_tools()
                print([tool.name for tool in tools.tools])
                result = await session.call_tool(
                    "buscar_produtos",
                    {"query": "bolo de milho", "limit": 10},
                )
                print(result.structuredContent)


asyncio.run(main())
```

O resultado inclui `structuredContent` tipado e um bloco textual JSON para
clientes que usam `content`. O teste também verifica `tools/list`, os schemas,
as três chamadas e o comportamento sem token.

## Contêiner e publicação remota

Para iniciar apenas o serviço MCP local:

```bash
docker compose up -d --build catalog-mcp
docker compose logs -f catalog-mcp
```

O Compose publica a porta somente em `127.0.0.1:8001`; `/healthz` é usado pelo
health check do contêiner. O processo dentro do contêiner escuta em `0.0.0.0`,
mas a porta do host continua restrita ao loopback.

O Otimiza CRM roda fora desse loopback. Para publicação, configure um nome DNS
público e HTTPS em um proxy reverso. Encaminhe `https://<host-publico>/mcp` para
`http://127.0.0.1:8001/mcp`, preserve o cabeçalho `Host`, e mantenha a porta
8001 fechada para acesso externo. Não publique banco, Redis, MinIO ou a API
interna para tornar o MCP acessível. Configure:

```dotenv
CATALOG_MCP_ALLOWED_HOSTS=localhost,127.0.0.1,mcatalog.example.com
CATALOG_MCP_ALLOWED_ORIGINS=
```

Mantenha `localhost` permitido para o health check do contêiner. Inclua a
origem HTTPS em `CATALOG_MCP_ALLOWED_ORIGINS` somente se o consumidor
enviar `Origin` (clientes servidor a servidor normalmente não enviam). Host não
autorizado recebe `421`; origem não autorizada recebe `403`. A validação de
`Host` ajuda a proteger contra DNS rebinding. O CRM também precisa resolver o
endereço público e alcançar o certificado TLS válido; `localhost` só funciona
na máquina onde o servidor roda.

O serviço aceita um token de serviço Bearer estático e não implementa OAuth.
Isso corresponde ao cabeçalho Bearer usado pelo cliente MCP externo existente
do CRM. O token MCP deve ter ao menos 32 caracteres. A API de origem, se
autenticada, usa credenciais separadas. O limite padrão é 120 requisições MCP
por minuto para o token configurado; tentativas não autenticadas são limitadas
por endereço remoto. Há também timeout de ferramenta de 12 segundos, no máximo
8 ferramentas simultâneas, corpo de requisição de 1 MiB, payload da origem de
5 MB e resposta MCP de 128 KiB. Ajuste somente via ambiente e mantenha a porta
atrás do proxy TLS.

Os logs JSON registram ferramenta, duração, status, origem, código de erro e
correlation ID; não incluem query, produto ou token. `GET /healthz` é somente
liveness, sem consultar dependências nem expor detalhes da origem.

## Cadastro no Otimiza CRM

O código local do DeskcommCRM confirma suporte a Streamable HTTP, cabeçalho
`Authorization: Bearer`, descoberta `tools/list`, chamadas `tools/call` e
auditoria `mcp.tool_called`. Não foi feito cadastro nem chamada em uma instância
remota do CRM durante esta implementação.

1. Um administrador registra o endereço HTTPS completo terminado em `/mcp` e o
   token de serviço na área de servidores MCP externos da organização.
2. Use **Testar conexão** para descobrir os nomes. Confirme
   `listar_categorias`, `buscar_produtos` e `detalhes_produto`.
3. No agente de atendimento correto, habilite somente essas três ferramentas
   como leitura (`mcp_externo:leitura:<nome>`). Não habilite ferramentas de
   escrita. A opção **Usar o servidor de ferramentas externo durante o
   atendimento** precisa ser ligada para o MCP entrar nos turnos de conversa.
4. Em ambiente de teste autorizado, pergunte: **“Vocês têm bolo de milho?”**.
   Confirme que a busca é chamada e que nome/preço são os dados retornados pela
   ferramenta. Se não houver resultado ou a origem estiver indisponível, o
   agente deve informar isso sem inventar dados.
5. Verifique o histórico/uso de capacidades do agente. Cada chamada deve gerar
   a auditoria `mcp.tool_called` com nome da ferramenta e resultado.
6. Para alergênicos, o agente deve dizer que a origem não informa a composição
   confirmada e encaminhar para atendimento humano quando a restrição exigir
   confirmação.

O catálogo é dado geral, não um dado do contato. O servidor não recebe nem usa
identificadores de cliente para filtrar produtos. Não adicione ferramentas de
contato ou outros dados pessoais a esta conexão.

## Diagnóstico e reversão

| Sintoma | Verificação |
| --- | --- |
| Não conecta | Confirme DNS público, TLS, rota `/mcp`, proxy para `127.0.0.1:8001`, firewall e acesso de saída do CRM. |
| `401` | Compare o token do segredo do CRM com `CATALOG_MCP_BEARER_TOKEN`; confirme o prefixo Bearer e a rotação dos dois lados. |
| `421` / `403` | Ajuste `CATALOG_MCP_ALLOWED_HOSTS`; se houver cabeçalho `Origin`, configure a origem HTTPS exata. |
| Ferramenta não aparece | Rode `tools/list` pelo cliente oficial, confirme endpoint e nome exato; no CRM, habilite a ferramenta no agente certo. |
| Erro `CATALOG_SOURCE_*` | Confira URL, autenticação e disponibilidade da API de catálogo, além de `EXTERNAL_API_PAGINATION_MODE=none`. O MCP não usa dados locais em fallback. |
| Erro de limite ou timeout | Verifique tamanho retornado pela origem, limites do serviço, logs JSON e correlation ID. |

Para reverter, retire a conexão ou as ferramentas do agente no CRM, remova o
encaminhamento `/mcp` do proxy e execute `docker compose stop catalog-mcp`.
Depois, invalide o token se não for mais utilizado. O MCP não cria dados no
banco, então não há migration nem limpeza de catálogo para reverter.

## Verificações e pendências

Os testes locais usam fixtures e o cliente MCP oficial; não dependem de
credenciais nem disponibilidade de serviços externos. A chamada à API real, a
publicação com HTTPS e a validação/cadastro no CRM continuam pendentes e não
devem ser descritas como aprovadas até serem executadas em ambiente autorizado.

## Referências do protocolo

- [SDK Python oficial do MCP, documentação da linha v1](https://py.sdk.modelcontextprotocol.io/v1/)
- [Servidor FastMCP e transporte Streamable HTTP](https://py.sdk.modelcontextprotocol.io/v1/server/)
- [Cliente Streamable HTTP do SDK Python](https://py.sdk.modelcontextprotocol.io/v1/client/)
- [Notas oficiais da versão 1.30.0](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v1.30.0)
