# doe-sp-monitor

Textos brutos dos Diários Oficiais de São Paulo, Minas Gerais e Rio de Janeiro, nas pastas de sempre (`doe_sp/`, `alesp/`, `mg/`, `rj/`). Esses textos não são filtrados por palavra-chave.

## Aviso para a leitura automática: pasta `complementar/`

Parte do conteúdo dos PDFs originais não entra no texto extraído. Isso acontece quando a página traz tabela, fórmula, fluxograma, foto ou anexo escaneado em imagem, e quando uma tabela sai do extrator com as colunas ou as células separadas, fora da ordem visual.

Por isso, a cada coleta, o coletor grava nesta pasta um material complementar do dia. Ele não substitui os textos brutos: serve para a leitura automática consultar o que ficou de fora do texto.

### Onde fica e como se chama

Pasta: `complementar/`

- `complementar/AAAA-MM-DD_SP_trechos_nao_lidos.pdf`
- `complementar/AAAA-MM-DD_MG_trechos_nao_lidos.pdf`
- `complementar/AAAA-MM-DD_RJ_trechos_nao_lidos.pdf`
- `complementar/AAAA-MM-DD_INDICE.md`

O PDF de um estado só é gerado se houver pelo menos uma página a incluir naquele dia.

### O que ler

1. Leia primeiro `complementar/AAAA-MM-DD_INDICE.md`. Ele lista, por estado, quais PDFs foram analisados, quais páginas originais entraram no PDF complementar e o motivo: `imagem não extraída`, `tabela desorganizada`, ou os dois.
2. Abra o PDF complementar do estado. Cada página tem um marcador (bookmark) com o diário de origem, a data da edição, o número da página original e o motivo.
3. Continue lendo os textos brutos nas pastas habituais. O complementar só acrescenta as páginas que o texto não recuperou.

Se o índice disser que o Jornal Minas Gerais não foi analisado, é porque o PDF válido daquele dia não estava disponível ou a edição tinha sido descartada. Não use edições descartadas.

### Retenção

A pasta `complementar/` guarda os últimos 7 dias. Arquivos mais antigos são removidos automaticamente para não inflar o repositório. Os PDFs originais continuam no Google Drive, na pasta Diarios_Estaduais_PDFs.
