# Monitoramento Renault E-comm BR

Valida imagens e exercita heuristicamente o fluxo de compra/reserva na loja:
https://loja.renault.com.br/

## Como executar
1. Instale dependências:
   - Python 3.11
   - Playwright: `python -m playwright install --with-deps`

2. Rode:
   - `python test_renault_store.py`
   - Ou forçando URL: `python test_renault_store.py --url https://loja.renault.com.br/`

## Variáveis de ambiente
- ECOMM_URL (default: `https://loja.renault.com.br/`)
- HEADLESS (`true`/`false`)
- FAIL_ON_NO_IMAGE (`true`/`false`)
- FAIL_ON_PURCHASE_FAIL (`true`/`false`)
- ACCEPT_LANGUAGE (default: `pt-BR,pt;q=0.9`)
- MIN_IMG_WIDTH (default: `150`)
- MIN_IMG_HEIGHT (default: `100`)

## Saídas
- Pasta `relatorios/` com:
  - Excel: `report_ecomm_YYYYMMDD_HHMM.xlsx`
  - Screenshots: `screenshot_YYYYMMDD_HHMMSS_[home|step1|step2|step3].png`

## CI
- `.github/workflows/main.yml` e `.github/workflows/test-ecomm.yml` já configurados
- Artefatos são publicados como “Artifacts” no GitHub Actions