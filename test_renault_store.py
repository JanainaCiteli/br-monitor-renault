import os
import sys
import re
import datetime
import pandas as pd
from playwright.sync_api import sync_playwright

# Botões/links comuns de consentimento (cookies, LGPD, banners)
CONSENT_BUTTONS = [
    "Aceitar", "Aceitar todos", "Aceitar cookies",
    "Aceptar", "Aceptar todo",
    "Accept", "Accept all",
    "OK", "Entendi", "Fechar", "Concordo", "Prosseguir",
]

# CTAs comuns na home/listagem para iniciar o fluxo
START_PURCHASE_LABELS = [
    "Comprar", "Comprar agora", "Comprar online",
    "Monte o seu", "Monte o seu Renault",
    "Configurar", "Configurar e comprar", "Configurar e reservar", "Configure e reserve",
    "Personalizar", "Customizar",
    "Quero este", "Eu quero", "Tenho interesse",
    "Reservar", "Escolher", "Ir para compra", "Ir para a compra",
]

# CTAs comuns na seleção do veículo/versão
SELECT_VEHICLE_LABELS = [
    "Quero este", "Configurar", "Reservar", "Escolher",
    "Selecionar", "Selecionar versão", "Escolher versão",
    "Ver detalhes", "Ver versões", "Adicionar ao carrinho", "Ir para reserva",
]

# CTAs de avanço nas etapas (checkout, pagamento, etc.)
NEXT_STEP_LABELS = [
    "Continuar", "Prosseguir", "Avançar",
    "Ir para checkout", "Ir para o checkout",
    "Finalizar", "Finalizar compra", "Próximo",
    "Continuar para pagamento", "Ir para pagamento", "Ir para entrega",
    "Ir para identificação", "Continuar para checkout",
]

# Textos esperados e suspeitos para validação de conteúdo (i18n e sanity checks)
EXPECTED_TEXTS_HOME = [
    "configure e reserve",
    "eu quero",
    "versões a partir de",
    "políticas de privacidade",
]
SUSPICIOUS_TEXT_PATTERNS = [
    r"\bundefined\b", r"\bnull\b", r"\bNaN\b",
    r"lorem ipsum", r"R\$\s*0,00", r"R\$\s*0.00",
]


def run_renault_test(url=None):
    # URL do e-comm pode ser configurada por variável de ambiente (padrão BR) ou via CLI
    if not url:
        url = os.getenv("ECOMM_URL", "https://loja.renault.com.br/")
    output_dir = "relatorios"
    os.makedirs(output_dir, exist_ok=True)

    # Permitir calibrar o tamanho mínimo de imagem via env
    min_img_w = int(os.getenv("MIN_IMG_WIDTH", "150"))
    min_img_h = int(os.getenv("MIN_IMG_HEIGHT", "100"))

    results = []
    print(f"Iniciando Playwright em: {url}")

    with sync_playwright() as p:
        headless = os.getenv("HEADLESS", "true").lower() == "true"
        browser = p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )

        # Aplica Accept-Language e locale no BrowserContext (mais robusto no CI)
        accept_language = os.getenv("ACCEPT_LANGUAGE", "pt-BR,pt;q=0.9")
        user_agent_override = os.getenv(
            "USER_AGENT_OVERRIDE",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        block_sw = os.getenv("BLOCK_SERVICE_WORKERS", "false").lower() == "true"
        context = browser.new_context(
            locale="pt-BR",
            user_agent=user_agent_override,
            extra_http_headers={"Accept-Language": accept_language},
            service_workers="block" if block_sw else "allow",
        )

        # Inicia tracing para evidências
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        trace_path = os.path.join(output_dir, f"trace_{ts}.zip")
        try:
            context.tracing.start(screenshots=True, snapshots=True, sources=True)
        except Exception:
            trace_path = "N/A"

        page = context.new_page()
        page.set_default_timeout(90000)

        # Anti-bot spoof antes de qualquer script da página
        try:
            page.add_init_script("""
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
window.chrome = window.chrome || { runtime: {} };
            """)
        except Exception:
            pass

        # Captura logs do console com filtros para ruídos conhecidos
        console_logs = []
        IGNORE_CONSOLE_PATTERNS = [
            "Blocked script execution in 'about:blank' because the document's frame is sandboxed",
            'The key "target-densitydpi" is not supported',
            "Hotjar not launching due to suspicious userAgent",
        ]

        def on_console(msg):
            try:
                txt = msg.text
                if any(p in txt for p in IGNORE_CONSOLE_PATTERNS):
                    return
                console_logs.append(f"{datetime.datetime.now().isoformat()} [{msg.type}] {txt}")
            except Exception:
                pass

        page.on("console", on_console)

        # Bloqueio opcional de terceiros
        try:
            if os.getenv("BLOCK_THIRD_PARTY", "false").lower() == "true":
                blocked_patterns = [
                    "static.hotjar.com", "hotjar.com",
                    "googletagmanager.com", "www.googletagmanager.com",
                    "google-analytics.com",
                    "connect.facebook.net", "bat.bing.com",
                ]
                def should_block(u: str) -> bool:
                    return any(pat in u for pat in blocked_patterns)
                context.route("**/*", lambda route: route.abort() if should_block(route.request.url) else route.continue_())
        except Exception:
            pass

        try:
            page.goto(url)
            page.wait_for_load_state("networkidle")

            # Fecha banners de consentimento (best-effort)
            for label in CONSENT_BUTTONS:
                try:
                    page.get_by_role("button", name=label).click(timeout=2000)
                except Exception:
                    try:
                        page.get_by_role("link", name=label).click(timeout=2000)
                    except Exception:
                        try:
                            loc = page.get_by_text(label, exact=False).first
                            if loc.is_visible():
                                loc.click(timeout=1500)
                        except Exception:
                            pass

            # Scroll para acionar lazy-loading de imagens
            try:
                for _ in range(10):
                    page.mouse.wheel(0, 2000)
                    page.wait_for_timeout(500)
                page.evaluate("window.scrollTo(0, 0)")
            except Exception as e:
                print(f"Falha ao rolar página para lazy-load: {e}")

            # Aguarda pelo menos uma imagem na página
            page.wait_for_selector("img", timeout=90000)

            img_locator = page.locator("img")
            total_imgs = img_locator.count()
            print(f"Total de <img> na página: {total_imgs}")

            vehicle_images = []
            for i in range(total_imgs):
                img = img_locator.nth(i)
                try:
                    visible = img.is_visible()
                    natural_width = img.evaluate("el => el.naturalWidth")
                    natural_height = img.evaluate("el => el.naturalHeight")
                    complete = img.evaluate("el => el.complete")
                    current_src = img.evaluate("el => el.currentSrc || el.src || ''")
                    absolute_src = (
                        page.evaluate("src => new URL(src, document.baseURI).href", current_src)
                        if current_src else ""
                    )
                    alt = img.get_attribute("alt") or ""

                    if (
                        visible and complete and
                        natural_width >= min_img_w and natural_height >= min_img_h and
                        absolute_src and absolute_src.startswith("http")
                    ):
                        vehicle_images.append({
                            "src": absolute_src,
                            "alt": alt,
                            "width": natural_width,
                            "height": natural_height,
                        })
                except Exception as e:
                    print(f"Imagem {i} ignorada por erro: {e}")
                    continue

            # Verificação de status HTTP das imagens coletadas
            broken_images = []
            try:
                try:
                    user_agent = page.evaluate("() => navigator.userAgent")
                except Exception:
                    user_agent = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118 Safari/537.36"

                api_ctx = p.request.new_context(
                    user_agent=user_agent,
                    extra_http_headers={
                        "Referer": url,
                        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                        "Accept-Language": accept_language,
                    }
                )

                for vi in vehicle_images:
                    try:
                        resp = api_ctx.get(vi["src"], timeout=45000)
                        status = resp.status
                        vi["httpStatus"] = status
                        if status >= 400:
                            broken_images.append(vi)
                    except Exception as e:
                        vi["httpStatus"] = -1
                        broken_images.append(vi)
                        print(f"Falha ao requisitar imagem {vi['src']}: {e}")
            except Exception as e:
                print(f"Falha ao criar contexto de API do Playwright: {e}")

            status_images = "PASS" if len(vehicle_images) > 0 else "FAIL"
            details_images = (
                f"{len(vehicle_images)} imagem(ns) de veículo visível(is) detectada(s). "
                f"Imagens quebradas (HTTP>=400 ou erro): {len(broken_images)}."
                if vehicle_images else
                "Nenhuma imagem de veículo visível detectada."
            )

            screenshot_home = os.path.join(output_dir, f"screenshot_{ts}_home.png")
            try:
                page.screenshot(path=screenshot_home, full_page=True)
                print(f"Screenshot salvo em: {screenshot_home}")
            except Exception as e:
                print(f"Falha ao salvar screenshot: {e}")
                screenshot_home = "N/A"

            # Validação de textos da página (conteúdo)
            status_texts = "FAIL"
            details_texts = ""
            title_text = ""
            h1_texts = []
            expected_found = []
            suspicious_found = []
            try:
                title_text = page.title()
            except Exception:
                title_text = ""
            try:
                body_text = page.locator("body").inner_text(timeout=60000)
            except Exception:
                try:
                    body_text = page.content()
                except Exception:
                    body_text = ""
            try:
                # h1 headings
                h1s = page.locator("h1")
                count_h1 = min(5, h1s.count())
                for i in range(count_h1):
                    try:
                        txt = h1s.nth(i).inner_text().strip()
                        if txt:
                            h1_texts.append(txt)
                    except Exception:
                        pass
            except Exception:
                pass

            # Expected texts
            for t in EXPECTED_TEXTS_HOME:
                try:
                    if t.lower() in (body_text or "").lower():
                        expected_found.append(t)
                except Exception:
                    pass

            # Suspicious
            for pat in SUSPICIOUS_TEXT_PATTERNS:
                try:
                    if re.search(pat, body_text or "", re.IGNORECASE):
                        suspicious_found.append(pat)
                except Exception:
                    pass

            # Regras de aprovação de textos
            if (expected_found or title_text) and not suspicious_found and (len(h1_texts) > 0):
                status_texts = "PASS"
            else:
                status_texts = "FAIL"
            details_texts = (
                f"Title: '{title_text}'. H1s: {h1_texts[:3]}. "
                f"Esperados encontrados: {expected_found[:3]}. "
                f"Suspeitos encontrados: {suspicious_found[:3]}"
            )

            # Fluxo de compra (heurístico)
            purchase_flow_steps = []
            purchase_status = "FAIL"
            purchase_details = "Fluxo não iniciado"
            screenshot_step1 = screenshot_step2 = screenshot_step3 = "N/A"
            try:
                clicked = False
                for label in START_PURCHASE_LABELS:
                    try:
                        page.get_by_role("button", name=label).click(timeout=3000)
                        clicked = True
                        purchase_flow_steps.append(f"CTA inicial clicada: {label}")
                        break
                    except Exception:
                        try:
                            page.get_by_role("link", name=label).click(timeout=3000)
                            clicked = True
                            purchase_flow_steps.append(f"CTA inicial (link) clicada: {label}")
                            break
                        except Exception:
                            try:
                                loc = page.get_by_text(label, exact=False).first
                                if loc.is_visible():
                                    loc.click(timeout=2500)
                                    clicked = True
                                    purchase_flow_steps.append(f"CTA inicial (texto) clicada: {label}")
                                    break
                            except Exception:
                                pass
                if clicked:
                    page.wait_for_load_state("domcontentloaded")
                    screenshot_step1 = os.path.join(output_dir, f"screenshot_{ts}_step1.png")
                    try:
                        page.screenshot(path=screenshot_step1, full_page=True)
                    except Exception:
                        screenshot_step1 = "N/A"

                    selected = False
                    for label in SELECT_VEHICLE_LABELS:
                        try:
                            page.get_by_role("button", name=label).click(timeout=3000)
                            selected = True
                            purchase_flow_steps.append(f"Veículo selecionado: {label}")
                            break
                        except Exception:
                            try:
                                page.get_by_role("link", name=label).click(timeout=3000)
                                selected = True
                                purchase_flow_steps.append(f"Veículo selecionado (link): {label}")
                                break
                            except Exception:
                                try:
                                    loc = page.get_by_text(label, exact=False).first
                                    if loc.is_visible():
                                        loc.click(timeout=2500)
                                        selected = True
                                        purchase_flow_steps.append(f"Veículo selecionado (texto): {label}")
                                        break
                                except Exception:
                                    pass
                    if selected:
                        page.wait_for_load_state("networkidle")
                        screenshot_step2 = os.path.join(output_dir, f"screenshot_{ts}_step2.png")
                        try:
                            page.screenshot(path=screenshot_step2, full_page=True)
                        except Exception:
                            screenshot_step2 = "N/A"

                    proceeded = False
                    for label in NEXT_STEP_LABELS:
                        try:
                            page.get_by_role("button", name=label).click(timeout=3000)
                            proceeded = True
                            purchase_flow_steps.append(f"Avanço no fluxo: {label}")
                            break
                        except Exception:
                            try:
                                page.get_by_role("link", name=label).click(timeout=3000)
                                proceeded = True
                                purchase_flow_steps.append(f"Avanço no fluxo (link): {label}")
                                break
                            except Exception:
                                try:
                                    loc = page.get_by_text(label, exact=False).first
                                    if loc.is_visible():
                                        loc.click(timeout=2500)
                                        proceeded = True
                                        purchase_flow_steps.append(f"Avanço no fluxo (texto): {label}")
                                        break
                                except Exception:
                                    pass
                    if proceeded:
                        page.wait_for_load_state("networkidle")
                        screenshot_step3 = os.path.join(output_dir, f"screenshot_{ts}_step3.png")
                        try:
                            page.screenshot(path=screenshot_step3, full_page=True)
                        except Exception:
                            screenshot_step3 = "N/A"

                    if clicked and (selected or proceeded):
                        purchase_status = "PASS"
                        purchase_details = ", ".join(purchase_flow_steps)
                    else:
                        purchase_status = "FAIL"
                        purchase_details = ", ".join(purchase_flow_steps) if purchase_flow_steps else "CTA não encontrada"
                else:
                    purchase_status = "FAIL"
                    purchase_details = "CTA inicial (Comprar/Configurar/etc.) não encontrada"
            except Exception as e:
                purchase_status = "ERROR"
                purchase_details = f"Exceção no fluxo de compra: {e}"

            img_previews = [vi["src"] for vi in vehicle_images[:5]]
            broken_previews = [vi["src"] for vi in broken_images[:5]] if broken_images else []

            # Salva logs de console
            logs_path = os.path.join(output_dir, f"logs_{ts}.txt")
            try:
                with open(logs_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(console_logs))
            except Exception:
                logs_path = "N/A"

            results.append({
                "Data": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "URL": url,
                "QtdImagensVeiculoVisiveis": len(vehicle_images),
                "QtdImagensQuebradas": len(broken_images),
                "StatusImagens": status_images,
                "DetalhesImagens": details_images,
                "StatusTextos": status_texts,
                "DetalhesTextos": details_texts,
                "StatusCompra": purchase_status,
                "DetalhesCompra": purchase_details,
                "TituloPagina": title_text,
                "ScreenshotHome": screenshot_home,
                "ScreenshotStep1": screenshot_step1,
                "ScreenshotStep2": screenshot_step2,
                "ScreenshotStep3": screenshot_step3,
                "ImagensExemplo": "; ".join(img_previews) if img_previews else "",
                "ImagensQuebradasExemplo": "; ".join(broken_previews) if broken_previews else "",
                "Trace": trace_path,
                "ConsoleLogs": logs_path,
            })

        except Exception as e:
            print(f"Erro na execução: {e}")
            results.append({
                "Data": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "URL": url,
                "QtdImagensVeiculoVisiveis": 0,
                "QtdImagensQuebradas": 0,
                "StatusImagens": "ERROR",
                "DetalhesImagens": f"Exceção ao validar imagens: {e}",
                "StatusTextos": "ERROR",
                "DetalhesTextos": "Validação de textos não executada por erro geral",
                "StatusCompra": "ERROR",
                "DetalhesCompra": "Fluxo não executado por erro geral",
                "TituloPagina": "",
                "ScreenshotHome": "N/A",
                "ScreenshotStep1": "N/A",
                "ScreenshotStep2": "N/A",
                "ScreenshotStep3": "N/A",
                "ImagensExemplo": "",
                "ImagensQuebradasExemplo": "",
                "Trace": "N/A",
                "ConsoleLogs": "N/A",
            })
        finally:
            try:
                # para e salva o trace
                if trace_path != "N/A":
                    context.tracing.stop(path=trace_path)
            except Exception:
                pass
            try:
                context.close()
            except Exception:
                pass
            browser.close()

    df = pd.DataFrame(results)
    filename = os.path.join(output_dir, f"report_ecomm_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.xlsx")
    df.to_excel(filename, index=False)
    print(f"Relatório gerado: {filename}")
    print(df.head())

    fail_on_no_image = os.getenv("FAIL_ON_NO_IMAGE", "false").lower() == "true"
    fail_on_purchase_fail = os.getenv("FAIL_ON_PURCHASE_FAIL", "false").lower() == "true"
    fail_on_text_invalid = os.getenv("FAIL_ON_TEXT_INVALID", "false").lower() == "true"

    final_images_status = results[-1].get("StatusImagens", "ERROR")
    final_purchase_status = results[-1].get("StatusCompra", "ERROR")
    final_text_status = results[-1].get("StatusTextos", "ERROR")

    should_fail = (
        (fail_on_no_image and final_images_status != "PASS") or
        (fail_on_purchase_fail and final_purchase_status != "PASS") or
        (fail_on_text_invalid and final_text_status != "PASS")
    )

    if should_fail:
        print("Condições de falha atendidas. Encerrando com erro.")
        sys.exit(1)


if __name__ == "__main__":
    # Suporte a argumento CLI --url para forçar a URL e ignorar variáveis de ambiente
    cli_url = None
    if len(sys.argv) >= 3 and sys.argv[1] == "--url":
        cli_url = sys.argv[2]
    elif len(sys.argv) == 2 and sys.argv[1].startswith("http"):
        cli_url = sys.argv[1]
    run_renault_test(url=cli_url)
