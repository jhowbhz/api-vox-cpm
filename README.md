<h1 align="center">
  <img src="assets/api-vox-cpm.svg" width="100%" alt="API VoxCPM">
</h1>

<p align="center">
  <strong>Transforme texto em fala no seu computador com o VoxCPM2.</strong><br>
  30 idiomas · 4 vozes de referência · áudio mono a 48 kHz · WAV, MP3 e Ogg Vorbis
</p>

<p align="center">
  <a href="#como-instalar">Instalação</a> ·
  <a href="#primeiro-pedido">Primeiro pedido</a> ·
  <a href="#vozes">Vozes</a> ·
  <a href="docs/README.md">Postman e Insomnia</a> ·
  <a href="http://127.0.0.1:8000/docs">Swagger local</a>
</p>

Envie uma frase em JSON e receba os bytes do áudio na própria resposta HTTP. Depois de baixar os pesos, a síntese e o Swagger UI funcionam offline. A API escuta em `127.0.0.1:8000` e atende uma requisição por vez.

## Primeiro pedido

Com o [servidor em execução](#como-instalar), abra o [Swagger UI](http://127.0.0.1:8000/docs), expanda **POST /tts** e escolha **Try it out → Execute**. Para usar o Postman, importe a [coleção](docs/postman.json) ou envie o JSON abaixo em **Body → raw → JSON**.

```http
POST http://127.0.0.1:8000/tts
Content-Type: application/json

{
  "text": "O trem para Belo Horizonte sai às oito. Vamos juntos?",
  "language": "pt-BR",
  "voice": "clara",
  "quality": "high quality",
  "format": "mp3",
  "download": true
}
```

O resultado é um **MP3**. A API salva uma cópia em `output/downloads/` e informa o nome no cabeçalho `Content-Disposition`. Se quiser apenas ouvir uma prévia no cliente, use `"download": false`.

<details>
<summary><strong>Gerar um WAV com cURL ou PowerShell</strong></summary>

Em um terminal Bash com cURL, use `--output` para gravar a resposta.

```bash
curl --fail --show-error http://127.0.0.1:8000/tts \
  -H 'Content-Type: application/json' \
  --data '{"text":"Olá! Tudo bem com você?","language":"pt"}' \
  --output fala.wav
```

No PowerShell, envie o corpo em UTF-8 para preservar os acentos.

```powershell
$json = '{"text":"Olá! Tudo bem com você?","language":"pt"}'
Invoke-WebRequest -Uri http://127.0.0.1:8000/tts -Method Post `
  -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($json)) `
  -OutFile .\fala.wav
```

</details>

## Como instalar

O ambiente testado usa **Windows x64**, **Python 3.11**, Git e [uv](https://docs.astral.sh/uv/). O arquivo de dependências contém as versões do PyTorch e do torchaudio para CUDA 12.6. A síntese foi testada em uma GTX 1080 com 8 GB de VRAM.

### 1. Prepare o ambiente no PowerShell

```powershell
git clone https://github.com/jhowbhz/api-vox-cpm.git
Set-Location api-vox-cpm
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-tts-windows.txt
```

### 2. Baixe o VoxCPM2 uma vez

Os [pesos da OpenBMB](https://huggingface.co/openbmb/VoxCPM2) ocupam cerca de 5 GB. O comando usa a revisão testada e salva os seis arquivos em `models/VoxCPM2/`.

```powershell
@'
from huggingface_hub import snapshot_download

snapshot_download(
    "openbmb/VoxCPM2",
    revision="7936080b41163874f38610f46f438e2c0757f9fd",
    local_dir="models/VoxCPM2",
    allow_patterns=[
        "config.json", "tokenizer.json", "tokenizer_config.json",
        "special_tokens_map.json", "audiovae.pth", "model.safetensors",
    ],
)
'@ | .\.venv\Scripts\python.exe -
```

### 3. Inicie a API

```powershell
.\.venv\Scripts\python.exe tts_api.py
```

Aguarde `Ready: POST http://127.0.0.1:8000/tts`. Deixe o terminal aberto e use outro para testar. Nas próximas vezes, basta repetir esta etapa na pasta do projeto. Para encerrar, use `Ctrl+C`.

> [!TIP]
> A API seleciona o dispositivo automaticamente. Para usar a CPU, defina `$env:VOXCPM_DEVICE = 'cpu'` antes de iniciar. No Windows, a API lê um tensor por vez para reduzir o pico de memória durante a carga. Para usar o carregador original, defina `$env:VOXCPM_STREAM_WEIGHTS = '0'`.

## Referência da API

| Método e rota | O que você recebe |
| --- | --- |
| `POST /tts` | Áudio binário gerado a partir do JSON |
| [`GET /voices`](http://127.0.0.1:8000/voices) | IDs das vozes, descrições e idiomas de referência |
| [`GET /languages`](http://127.0.0.1:8000/languages) | Idiomas, variantes regionais e modo automático |
| [`GET /docs`](http://127.0.0.1:8000/docs) | Swagger UI com exemplos editáveis e respostas |
| [`GET /openapi.json`](http://127.0.0.1:8000/openapi.json) | Contrato OpenAPI 3.0.3 para importar em outros clientes |

### Campos de `POST /tts`

O corpo aceita até 64 KiB de JSON em UTF-8. Apenas `text` e `language` são obrigatórios.

| Campo | Valor padrão | Como escolher |
| --- | --- | --- |
| `text` | Obrigatório | De 1 a 1.000 caracteres após remover espaços nas extremidades. |
| `language` | Obrigatório | Código ou nome em português ou inglês, como `pt`, `pt-BR`, `português`, `en` e `English`. Use `auto` para inferir pelo texto. |
| `voice` | `default` | `clara`, `davi`, `maya`, `noah` ou `default`. |
| `quality` | `standard` | `standard` usa 10 passos de síntese, `high` ou `high quality` usa 20 e `ultra` usa 30. |
| `format` | `wav` | `wav` (PCM de 16 bits), `mp3` ou `ogg` (Vorbis). |
| `download` | Omitido | Aceita os booleanos `true` e `false`. Veja os três modos abaixo. |

Escreva a frase no idioma desejado. O VoxCPM2 infere o idioma pelo texto, e a API usa uma instrução para orientar a pronúncia. As variantes `pt-BR`, `pt-PT`, `en-US` e `en-GB` são sugestões de sotaque. A API não traduz o texto.

Os níveis de qualidade são configurações desta API. Mais passos podem melhorar detalhes da fala e aumentam o tempo de geração. A taxa de amostragem permanece em 48 kHz. MP3 e Ogg Vorbis usam compressão com perdas.

### Entrega do áudio

| `download` | Resposta HTTP | Cópia no servidor |
| --- | --- | --- |
| Omitido | Anexo `speech.wav`, `speech.mp3` ou `speech.ogg` | Nenhuma |
| `false` | Prévia com `audio/wav`, `audio/mpeg` ou `audio/ogg` | Nenhuma |
| `true` | Anexo `application/octet-stream` com nome único | `output/downloads/voxcpm-*.ext` |

O **Send** do Postman pode exibir um player. Para escolher a pasta de destino pelo Postman, use **Send and Download**. Se `download` for `true`, isso gera uma segunda cópia. Os arquivos em `output/downloads/` ficam no disco até você removê-los.

## Vozes

Cada nome aponta para uma amostra sintética criada com o recurso *Voice Design* do VoxCPM2. Você pode baixar os WAVs de referência e ouvir o timbre antes de gerar a frase.

| ID | Amostra | Característica |
| --- | --- | --- |
| `clara` | [Português do Brasil · WAV](assets/voices/clara.wav) | Feminina, clara e descontraída |
| `davi` | [Português do Brasil · WAV](assets/voices/davi.wav) | Masculina, grave, em tom de narração |
| `maya` | [Inglês · WAV](assets/voices/maya.wav) | Feminina, animada e enfática |
| `noah` | [Inglês · WAV](assets/voices/noah.wav) | Masculina, suave e pausada |
| `default` | Sem amostra | O modelo escolhe uma voz a cada pedido |

Você pode combinar qualquer referência com outro idioma. O timbre e o sotaque podem variar entre gerações.

## Diagnóstico

A API retorna `200` com o áudio ou um erro em JSON, como `{"error":"format must be wav, mp3 or ogg."}`.

| HTTP | O que conferir |
| --- | --- |
| `400` ou `413` | JSON válido em UTF-8 com até 64 KiB. |
| `404` ou `405` | Caminho e método da rota. |
| `415` | Cabeçalho `Content-Type: application/json`. |
| `422` | Campos obrigatórios, tamanho do texto, IDs, formato e tipos. |
| `500` | Log do servidor, memória disponível e permissão de escrita na pasta de saída. |

A instância local dispensa autenticação. Mantenha o servidor restrito ao computador. Os downloads, o ambiente virtual e os pesos estão fora do controle de versão.

### Testes sem carregar os pesos

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_tts_api tests.test_stream_weights tests.test_openapi -v
```

---

**Créditos** · Este projeto adapta o [VoxCPM da OpenBMB](https://github.com/OpenBMB/VoxCPM) com uma API HTTP local, controles de síntese e carregamento por tensor no Windows. Consulte o [README original](README.upstream.md), a [documentação de integração](docs/README.md) e a [licença Apache 2.0](LICENSE).
