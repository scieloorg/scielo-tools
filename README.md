# SciELO Tools

Plataforma web para ferramentas de apoio à produção e publicação científica da rede SciELO.

**Stack:** Python 3.14, Django 6.0.5, Wagtail 8.0, Celery 5.3.6, Redis 8, PostgreSQL 18.

| Componente | Versão | Onde está definido |
|------------|--------|--------------------|
| Python | 3.14 | `compose/local/django/Dockerfile`, `pyproject.toml` (`target-version`) |
| Django | 6.0.5 | `requirements/base.txt` |
| Wagtail | 8.0 | `requirements/base.txt` |
| Django REST framework | 3.18.1 | `requirements/base.txt` |
| Celery | 5.3.6 | `requirements/base.txt` |
| redis (cliente Python) | 7.4.0 | `requirements/base.txt` |
| Redis (serviço local) | 8 | `local.yml` |
| PostgreSQL (imagem) | 18.4 | `compose/production/postgres/Dockerfile` |
| packtools (SPS) | 4.17.6 | `requirements/base.txt` |
| Ruff (dev) | 0.16.8 | `requirements/local.txt` |

Novas ferramentas são adicionadas como Django apps neste repositório.

---

## Desenvolvimento local

### Pré-requisitos

- Docker e Docker Compose
- Make
- Python 3.14 (recomendado) para rodar o Django no host com `./local.sh`

### Variáveis de ambiente

```bash
cd scielo-tools && mkdir -p .envs && cp -r .envs.example/.local .envs/
make configure_git_hooks   # opcional
```

### Opção 1 — tudo no Docker

```bash
make build
make up
```

Para acessar a aplicação pela primeira vez, crie um superusuário informando usuário, e-mail e senha:

```bash
make django_createsuperuser
```

Caso precise alterar a senha de um usuário existente:

```bash
docker compose -f local.yml run --rm django python manage.py changepassword NOME_UTILIZADOR
```

A aplicação fica em http://localhost:8000 (container `django`), redirecionando para o login do painel em `/admin/` (ou `/django-admin/` para o admin do Django).

### Produção

```bash
cp -r .envs.example/.production .envs/.production
docker compose -f production.yml up -d --build
```

O `production.yml` usa as imagens de `compose/production` (Gunicorn, Postgres, Redis, Celery e Ollama). A aplicação fica em http://localhost:5000. O projeto Compose é `scielo_tools_production`, separado do `local.yml`. `FRONT_URL`, `BODY_URL` e `REFERENCE_URL` apontam para `http://ollama:11434`. O contentor Ollama, local e de produção, puxa `qwen3.5:latest` ao arrancar (`OLLAMA_MODEL`). A primeira subida espera o download; o volume guarda o modelo.

### Opção 2 — Django no host com `./local.sh`

Útil para depurar no IDE: Postgres, Redis, Mailhog e Celery continuam no Docker; o `runserver` roda na máquina.

**Primeira vez:**

```bash
make build                 # imagens postgres/redis etc.
python3.14 -m venv .venv
.venv/bin/pip install -r requirements/local.txt
chmod +x local.sh          # se necessário
```

**Subir o ambiente:**

```bash
./local.sh
```

O script:

1. Verifica `.envs/.local/.django` e `.postgres` (mensagem de erro indica o `cp` acima se faltarem).
2. Usa `.venv/bin/python`, ou `python3.14`, ou `python3`, e exige Django instalado no ambiente escolhido.
3. Para o container `django` e sobe `postgres`, `redis`, `mailhog`, `celeryworker` e `celerybeat` via `local.yml`.
4. Define `USE_DOCKER=no`, `DJANGO_SETTINGS_MODULE=config.settings.local` e aponta Postgres/Redis/Mailhog para `127.0.0.1` (portas publicadas pelo Compose: Postgres **5439**, Redis **6399**).
5. Aponta `REFERENCE_URL`, `FRONT_URL` e `BODY_URL` para Llama/Ollama em **http://127.0.0.1:11434** (porta publicada pelo serviço `ollama` do `local.yml`). Esses três endereços são a IA local. `REFERENCE_REMOTE_URL` é o Ollama do SciELO e vale só para referências; front e body não o utilizam, porque não é possível saber se o texto do manuscrito é inédito.
6. Se existir `../packtools` ao lado do repositório, instala-o em modo editable no venv.
7. Aguarda o Postgres, executa `migrate` e inicia `runserver_plus` em http://localhost:8000 (host `0.0.0.0`, porta **8000**).

Mailhog (e-mail de desenvolvimento): http://localhost:8029.

Variáveis opcionais antes de `./local.sh`:

| Variável | Padrão | Uso |
|----------|--------|-----|
| `HOST_POSTGRES_PORT` | `5439` | Porta do Postgres no host |
| `HOST_REDIS_PORT` | `6399` | Porta do Redis no host |
| `RUNSERVER_HOST` | `0.0.0.0` | Bind do `runserver_plus` |
| `RUNSERVER_PORT` | `8000` | Porta HTTP |
| `LLAMA_HOST` | `127.0.0.1:11434` | Ollama/Llama local para marcação |
| `COMPOSE_FILE` | `local.yml` | Ficheiro Compose alternativo |

### Comandos úteis

```bash
make help                  # lista todos os targets
make django_migrate        # python manage.py migrate
make django_shell          # shell Django interativo
make django_createsuperuser
make stop                  # para os serviços do Compose
make lint                  # ruff check + ruff format --check
make format                # ruff format
make test                  # pytest (exclui marca llama)
```

Com `./local.sh` (Django no host), use o mesmo `manage.py` do venv, por exemplo `.venv/bin/python manage.py migrate`.

### Autenticação, senha e tokens

Com stack Docker (`make up` ou serviços já levantados pelo `./local.sh`):

```bash
make django_createsuperuser

docker compose -f local.yml run --rm django python manage.py changepassword NOME_UTILIZADOR

docker compose -f local.yml run --rm django python manage.py generate_password
docker compose -f local.yml run --rm django python manage.py generate_password --length 24
```

Validar uma senha candidata contra `AUTH_PASSWORD_VALIDATORS` (`config/settings/base.py`: comprimento mínimo, senha comum, numérica, similaridade ao utilizador):

```bash
docker compose -f local.yml run --rm django python manage.py shell -c "
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
User = get_user_model()
user = User.objects.filter(username='admin').first()
password = 'coloque-a-senha-aqui'
try:
    validate_password(password, user=user)
    print('Senha aceite pelos validadores.')
except ValidationError as e:
    print('Senha rejeitada:', '; '.join(e.messages))
"
```

Confirmar credenciais (login Django) e obter JWT para a API:

```bash
docker compose -f local.yml run --rm django python manage.py shell -c "
from django.contrib.auth import authenticate
user = authenticate(username='UTILIZADOR', password='SENHA')
print('OK' if user else 'Falhou')
"

eval "$(make bearer_token JWT_USERNAME=UTILIZADOR JWT_PASSWORD=SENHA)"
echo "$TOKEN"
```

O target `bearer_token` grava também `.token` e imprime `export TOKEN=...` para usar em `curl -H "Authorization: Bearer $TOKEN"`.

Tokens da API Wagtail (Headless):

```bash
docker compose -f local.yml run --rm django python manage.py api_tokens list
docker compose -f local.yml run --rm django python manage.py api_tokens create --help
```

Fixtures de utilizadores/grupos (`auth`):

```bash
make django_dump_auth
make django_load_auth
```

Apenas desenvolvimento local (`DEBUG=True`): `set_fake_passwords` define a mesma senha para todos os utilizadores — não usar fora de ambiente local.

### Verificações do projeto

```bash
docker compose -f local.yml run --rm django python manage.py check
docker compose -f local.yml run --rm django python manage.py check --deploy
docker compose -f local.yml run --rm django python manage.py sendtestemail destino@example.com
```

E-mail de teste com Mailhog levantado: interface em http://localhost:8029.

Deteção de segredos hardcoded no código (regras Bandit `S` via Ruff):

```bash
make lint
ruff check --select S .
```

---

## API REST

A base é `/api/v1/`. Com `make up` ou `./local.sh`, o endereço local é http://localhost:8000. Em produção (`production.yml`), a aplicação fica em http://localhost:5000.

Todas as rotas, excepto as de token, exigem `Authorization: Bearer $TOKEN`. O access token obtém-se em [Autenticação, senha e tokens](#autenticação-senha-e-tokens).

```bash
eval "$(make bearer_token JWT_USERNAME=UTILIZADOR JWT_PASSWORD=SENHA)"
```

Sem token, a API responde 401 ou 403. Corpo inválido responde 400. Manuscrito de outro utilizador responde 404. Se o Llama não estiver disponível, a marcação de referências, front ou body responde 503.

### Autenticação

| Método | Caminho | Corpo | Resposta |
|--------|---------|-------|----------|
| POST | `/api/v1/auth/token/` | JSON: `username`, `password` | `access`, `refresh` |
| POST | `/api/v1/auth/token/refresh/` | JSON: `refresh` | `access` |

### Marcação

O POST marca o texto. GET em `/api/v1/reference/`, `/api/v1/front/` e `/api/v1/body/` responde 405, e a interface navegável não mostra o formulário nesses três endereços. O GET de cada rota `docx/` mostra o formulário de upload.

| Método | Caminho | Corpo |
|--------|---------|-------|
| POST | `/api/v1/reference/` | JSON: `references` (texto com uma referência por linha, ou lista), `type` (`json`, `xml` ou `jats`; omissão `json`) |
| GET, POST | `/api/v1/reference/docx/` | multipart: `file` (`.docx`), `type` |
| POST | `/api/v1/front/` | JSON: `front` (texto), `type` (`json` ou `xml`), `language` (opcional, ex.: `pt`, `en`, `es`) |
| GET, POST | `/api/v1/front/docx/` | multipart: `file`, `type`, `language` |
| POST | `/api/v1/body/` | JSON ou multipart: `body`, `type` (`json` ou `xml`), `language`, `images` (campo repetível) ou `images_zip` |
| GET, POST | `/api/v1/body/docx/` | multipart: `file`, `type`, `language`, `images` ou `images_zip` |

Com `type` `jats` em referências, a resposta traz `ref_list` (XML SPS).

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"references":"Smith J. Nature. 2024.","type":"json"}' \
  http://localhost:8000/api/v1/reference/
```

### Manuscritos e traduções

O manuscrito tem de pertencer ao utilizador do token. O idioma da tradução tem de estar cadastrado como idioma original (`pt`, `en`, `es`), ser diferente do idioma do original, e ainda não existir para esse manuscrito.

`POST` em `translations/` grava o `.docx` e enfileira a marcação (resposta 201). `mark` volta a enfileirar. `incorporate` escreve o `<sub-article>` no XML do original. `withdraw` retira esse `<sub-article>`.

| Método | Caminho | Corpo |
|--------|---------|-------|
| GET, POST | `/api/v1/manuscripts/<id>/translations/` | POST multipart: `language`, `file` (`.docx`) |
| GET | `/api/v1/manuscripts/<id>/translations/<translation_id>/` | |
| POST | `/api/v1/manuscripts/<id>/translations/<translation_id>/mark/` | |
| POST | `/api/v1/manuscripts/<id>/translations/<translation_id>/incorporate/` | |
| POST | `/api/v1/manuscripts/<id>/translations/<translation_id>/withdraw/` | |
| GET | `/api/v1/manuscripts/<id>/translations/<translation_id>/xml/` | XML da tradução (`application/xml`) |
| GET | `/api/v1/manuscripts/<id>/xml/` | XML canónico do original (`application/xml`) |

O JSON da tradução tem `id`, `language`, `incorporation_status`, `subarticle_id`, `status` e `marking_error`. A listagem fica nesses campos. O detalhe e as respostas de POST incluem também `marking_status`.

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  -F "language=en" \
  -F "file=@fixtures/ean-2025-0195/ean-2025-0195-en.docx" \
  http://localhost:8000/api/v1/manuscripts/{PK}/translations/
```

---

## Marcação de artigo pela linha de comando

A stack local tem de estar no ar (`make up`). A marcação corre no serviço `celeryworker`. Os caminhos dos DOCX são os de dentro do contentor, iguais aos do repositório porque o código está montado em `/app`. Um ficheiro escrito em `/tmp` dentro do contentor desaparece com `--rm`. Para ficar no disco, use `/app/tmp/...` (no host: `tmp/...`).

Idiomas aceites: `pt`, `en`, `es`. O idioma da tradução tem de ser diferente do idioma do original.

Os exemplos usam o pacote `fixtures/ean-2025-0195`. Troque os caminhos e o pk pelo artigo que for marcar. O Makefile não tem pacote por omissão: `LANGUAGE`, `DOCX` e, quando couber, `PK`, `TRANSLATION_LANGUAGE` e `TRANSLATION_DOCX` são obrigatórios.

### mark_original

Marca um DOCX no idioma original. Não cria tradução nem `<sub-article>`. Imprime o pk do manuscrito. Com `--output`, espera a marcação (até 30 minutos) e grava o `assembled_xml`.

1. Sem gravar ficheiro

```bash
docker compose -f local.yml run --rm django python manage.py mark_original \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx
```

```bash
make mark_original LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx
```

2. Gravando o XML

```bash
docker compose -f local.yml run --rm django python manage.py mark_original \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  --output /app/tmp/ean-2025-0195/original.xml
```

```bash
make mark_original LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  OUTPUT=/app/tmp/ean-2025-0195/original.xml
```

### mark_translation

Marca o DOCX de tradução de um original já gravado. O argumento posicional é o pk desse original. Imprime o pk da tradução. Não grava ficheiro. Sem `--incorporate`, o XML do original fica sem `<sub-article>`.

1. Sem incorporar

```bash
docker compose -f local.yml run --rm django python manage.py mark_translation {PK} \
  --language en --docx fixtures/ean-2025-0195/ean-2025-0195-en.docx
```

```bash
make mark_translation PK={PK} TRANSLATION_LANGUAGE=en \
  TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx
```

2. Incorporando no XML do original

O `<sub-article>` entra quando a marcação da tradução termina.

```bash
docker compose -f local.yml run --rm django python manage.py mark_translation {PK} \
  --language en --docx fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  --incorporate
```

```bash
make mark_translation PK={PK} TRANSLATION_LANGUAGE=en \
  TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx INCORPORATE=1
```

### mark_article

Marca o DOCX do idioma original e o DOCX da tradução na mesma chamada. Imprime os dois pks (original e tradução). `--output` só é aceite junto com `--incorporate`. Sem essa flag o comando recusa e não grava ficheiro.

1. Sem incorporar

```bash
docker compose -f local.yml run --rm django python manage.py mark_article \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  --translation-language en --translation-docx fixtures/ean-2025-0195/ean-2025-0195-en.docx
```

```bash
make mark_article LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  TRANSLATION_LANGUAGE=en TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx
```

2. Incorporando, sem gravar ficheiro

```bash
docker compose -f local.yml run --rm django python manage.py mark_article \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  --translation-language en --translation-docx fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  --incorporate
```

```bash
make mark_article LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  TRANSLATION_LANGUAGE=en TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  INCORPORATE=1
```

3. Incorporando e gravando o XML do original com `<sub-article>`

```bash
docker compose -f local.yml run --rm django python manage.py mark_article \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  --translation-language en --translation-docx fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  --incorporate \
  --output /app/tmp/ean-2025-0195/original-with-sub-article.xml
```

```bash
make mark_article LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  TRANSLATION_LANGUAGE=en TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  INCORPORATE=1 OUTPUT=/app/tmp/ean-2025-0195/original-with-sub-article.xml
```

A última linha da opção 3, quando o ficheiro é gravado, é `has_sub_article True`.

### Mais de uma tradução

`mark_article` marca o original e uma tradução. Cada idioma a mais entra com `mark_translation`, no pk do original impresso por `mark_article`. Os idiomas aceites continuam a ser `pt`, `en` e `es`, e cada tradução tem de ser diferente do original e das traduções já gravadas.

1. Original e primeira tradução

```bash
docker compose -f local.yml run --rm django python manage.py mark_article \
  --language pt --docx fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  --translation-language en --translation-docx fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  --incorporate
```

```bash
make mark_article LANGUAGE=pt DOCX=fixtures/ean-2025-0195/ean-2025-0195-pt.docx \
  TRANSLATION_LANGUAGE=en TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-en.docx \
  INCORPORATE=1
```

2. Segunda tradução no mesmo original

Troca `{PK}` pelo pk do original impresso no passo anterior. `--incorporate` escreve o `<sub-article>` dessa tradução no XML do original quando a marcação termina.

```bash
docker compose -f local.yml run --rm django python manage.py mark_translation {PK} \
  --language es --docx fixtures/ean-2025-0195/ean-2025-0195-es.docx \
  --incorporate
```

```bash
make mark_translation PK={PK} TRANSLATION_LANGUAGE=es \
  TRANSLATION_DOCX=fixtures/ean-2025-0195/ean-2025-0195-es.docx INCORPORATE=1
```

Repete o passo 2 para cada idioma adicional, com `--language` e `--docx` desse idioma.

---

## Estrutura do projeto

| App / diretório | Descrição |
|-----------------|-----------|
| `config/` | Configuração Django (settings, URLs, Celery) |
| `core/` | Modelos base, Wagtail home, templates e static |
| `core_settings/` | Configurações editáveis do site (nome, logo, favicon) |
| `users/` | `CustomUser` (`AUTH_USER_MODEL`) |
| `front/` | Marcação do front do artigo (API REST, Llama local, XML SPS 1.10) |
| `body/` | Marcação do corpo do artigo (API REST, Llama local, XML SPS 1.10) |
| `compose/` | Dockerfiles e scripts de inicialização |
| `requirements/` | Dependências Python (base, local, production) |

---

## Qualidade de código

Lint e formatação usam **Ruff** (`pyproject.toml` na raiz). Não use Black nem isort.

### Comandos

Via Docker (padrão do Makefile):

```bash
make lint                  # ruff check . && ruff format --check .
make format                # ruff format .
make lint-fix              # ruff check --fix . && ruff format .
```

Com venv local (após `pip install -r requirements/local.txt`), na raiz do repositório:

```bash
ruff check --fix path/to/file.py   # lint com correção automática
ruff format path/to/file.py        # formatação (rodar depois do check --fix)
ruff check .                       # só verificar
ruff format --check .              # só verificar formatação
```

Ordem recomendada ao editar ficheiros: `ruff check --fix` e depois `ruff format`.

### Opções de formatação (`[tool.ruff]` e `[tool.ruff.format]`)

| Opção | Valor | Efeito |
|-------|--------|--------|
| `line-length` | `88` | Quebra de linha (alinhado ao estilo Black) |
| `target-version` | `py314` | Sintaxe Python 3.14 |
| `quote-style` | `double` | Strings com aspas duplas |

Pastas ignoradas pelo Ruff (lint e format): `.git`, `.venv`, `venv`, `dist`, `build`, `node_modules`, `staticfiles`, `*/migrations/*`, `docs`.

### Lint (`[tool.ruff.lint]`)

Regras ativas: `E`, `F`, `I` (imports/isort), `UP` (pyupgrade), `B` (bugbear), `S` (Bandit). Ignorado globalmente: `S101` (`assert` em testes de produção). Imports de apps do projeto em `known-first-party` (`config`, `core`, `body`, `front`, `reference`, etc.). Exceções por ficheiro em `[tool.ruff.lint.per-file-ignores]`.

Pytest lê `[tool.pytest.ini_options]` do mesmo `pyproject.toml`.

---

## Testes

```bash
make test
```

Ou via Docker Compose:

```bash
docker compose -f local.yml run --rm django pytest --reuse-db -m "not llama"
docker compose -f local.yml run --rm django python manage.py test --settings=config.settings.test
```
