# Teste a API VoxCPM

[Inicie o servidor](../README.md#como-instalar) e aguarde a mensagem `Ready`. Os arquivos desta pasta usam `http://127.0.0.1:8000`. Faça os testes na mesma máquina que executa a API.

| Cliente | Arquivo | Como usar |
| --- | --- | --- |
| Swagger UI | [Abrir no navegador](http://127.0.0.1:8000/docs) | Expanda uma operação, selecione **Try it out** e depois **Execute**. |
| Postman | [postman.json](postman.json) | Selecione **Import**, escolha o arquivo e abra a coleção. |
| Insomnia | [insomnia.json](insomnia.json) | Importe o arquivo como projeto Insomnia JSON v4. O ambiente base já aponta para a API local. |
| VS Code com REST Client ou JetBrains HTTP Client | [requests.http](requests.http) | Abra o arquivo e execute uma das requisições delimitadas por `###`. |
| Clientes compatíveis com OpenAPI 3 | [openapi.json](openapi.json) | Importe o arquivo ou informe a [URL local do contrato](http://127.0.0.1:8000/openapi.json). |

Para baixar o arquivo pelo GitHub, abra o link da tabela e use **Download raw file**. Você também pode baixá-lo pelo menu superior do Swagger UI local. Não é preciso criar uma conta ou gerar uma chave para acessar a API.

## Roteiro de teste

As coleções do Postman, do Insomnia e o arquivo HTTP contêm os mesmos 11 exemplos. A variável `baseUrl` define a origem do servidor. Confira o resultado em quatro passos.

1. **Consulte os catálogos.** Envie `GET /voices` para obter os IDs das vozes. Em `GET /languages`, consulte os códigos em `languages` e as sugestões de pronúncia em `variants`.
2. **Gere o primeiro áudio.** Execute a requisição de WAV com os campos obrigatórios. Espere `200 OK`, `Content-Type: audio/wav` e o anexo `speech.wav`. O modelo processa uma geração por vez.
3. **Salve um MP3.** Execute **Salvar MP3 com Clara em alta qualidade**. Com `download` igual a `true`, confira o arquivo em `output/downloads/` no computador da API. O nome no cabeçalho `Content-Disposition` corresponde ao arquivo salvo. A resposta contém os mesmos bytes.
4. **Confira uma falha esperada.** Envie o exemplo com `format` igual a `flac`. A API rejeita o formato antes de iniciar a geração. A resposta é `422` com `{"error":"format must be wav, mp3 or ogg."}`.

> [!NOTE]
> Se o cliente encerrar a requisição antes do fim da síntese, aumente o tempo limite e confira o terminal do servidor antes de repetir o pedido. Cada geração com `download: true` cria um arquivo novo.

## O que o Swagger mostra

Em **POST /tts**, escolha um dos seis exemplos no seletor **Examples**. A aba **Schema** mostra os tipos e os valores aceitos. Em **Responses**, confira os formatos binários de sucesso e os exemplos de erro em JSON. Nos catálogos, compare o exemplo estático com a resposta real de **Execute**.

O [contrato OpenAPI 3.0.3](openapi.json) é o mesmo arquivo servido por `GET /openapi.json`. O [Swagger UI 5.36.0](https://www.npmjs.com/package/swagger-ui-dist/v/5.36.0) utiliza o JavaScript e o CSS locais em [swagger-ui/](swagger-ui/), com o validador remoto desativado. Os [termos de licença](swagger-ui/LICENSE), [avisos](swagger-ui/NOTICE) e [créditos dos componentes](swagger-ui/swagger-ui-bundle.js.LICENSE.txt) acompanham os arquivos.

[Voltar ao guia da API](../README.md#referência-da-api)
