# Status modular

O status detalhado e a sequência de desbloqueio agora vivem em
[`roadmap.md`](roadmap.md). Esse arquivo é a fonte única de verdade consumida
pelo Deep Map.

## Estado atual

- Fundação funcional com API, módulo de usuários, SQLAlchemy, Alembic, Docker,
  testes, CI e documentação.
- Mais de 80 testes na suíte padrão, teste real de infraestrutura aprovado e
  cobertura total acima do gate de 80%.
- Ruff, MyPy estrito, formatação e regras arquiteturais aprovados.
- PostgreSQL, pgvector 0.8.0, Redis e MinIO validados em containers saudáveis.
- Alembic está em `0004_incremental_sync_evidence (head)`.
- O endpoint `/api/v1/ready` comprova banco, pgvector, Redis, MinIO e bucket.
- O contrato da API Doces Sonhos foi confirmado no código-fonte da origem:
  base local, rotas, filtros, listas sem paginação e schemas conhecidos.
- O cliente externo possui autenticação opcional, timeout, retry, correlation
  ID, erros explícitos, filtros confirmados e fake para testes.
- O mapper externo → interno está concluído, preserva `Decimal` e timestamps,
  tolera evolução de campos e não acopla aplicação ou domínio ao Pydantic.
- O pipeline percorre a fonte, controla concorrência e reprocessamento, registra
  falhas por item e normaliza produtos em um contrato canônico.
- O domínio de catálogo modela produtos, categorias, preços, imagens,
  disponibilidade, sincronização e proteção contra sobrescrita externa.
- Produtos, preços, imagens, categorias, execuções e rejeições possuem modelos,
  migration e persistência transacional no PostgreSQL.
- A sincronização incremental calcula fingerprint SHA-256 determinístico,
  classifica produtos como `created`, `updated` ou `unchanged`, evita trabalho
  repetido e persiste a evidência de cada mudança. Remoções automáticas seguem
  pendentes enquanto a API não fornecer tombstones ou uma listagem completa.
- O Módulo 10 implementa estratégia híbrida de imagens: URL externa preservada,
  download limitado e validado, hash SHA-256, chave determinística, deduplicação,
  metadados persistidos e fallback sem invalidar o produto.
- O Módulo 11 gera `ProductDocument` determinístico com template canônico,
  metadados filtráveis, versão e hash de conteúdo, pronto para embeddings.
- A validação contra a API em execução continua pendente; moeda e política de
  remoção ainda exigem decisão.
