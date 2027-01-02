# Licenças deferidas no Itaim Paulista

Site: https://leogcarvalho.github.io/diario-licencas-itaim/

Mostra as Licenças de Funcionamento do Empreenda Fácil **deferidas** pela Subprefeitura do Itaim Paulista, conforme publicadas no [Diário Oficial da Cidade de São Paulo](https://diariooficial.prefeitura.sp.gov.br/md_epubli_controlador.php?acao=inicio). Página não oficial.

- `coletor/coletar.py`: lê todas as edições do dia e extrai os deferimentos. Só usa a biblioteca padrão do Python.
- `dados/`: um arquivo por mês, só com os deferimentos. Os diários não são guardados.
- `site/`: a página de consulta.
- `.github/workflows/coleta.yml`: tenta coletar todo dia às 5h23, 6h23, 7h23 e 8h07 (São Paulo) e publica o site. O GitHub pode atrasar esses horários.

A cada coleta, os últimos 5 dias são revistos, para pegar edições extras, e dias que falharam são tentados de novo. Se algo falhar, a execução termina com erro em **Actions**.

Para coletar um período: **Actions > coleta e publicação > Run workflow**, com as datas no formato `AAAA-MM-DD`.

Testes: `python3 -m unittest discover -s testes`
