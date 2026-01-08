import os
import glob
import datetime
import pandas as pd
from docx import Document
from docx.shared import Inches


def main():
    rel_dir = "relatorios"
    os.makedirs(rel_dir, exist_ok=True)

    # Encontra o último relatório Excel gerado
    reports = sorted(glob.glob(os.path.join(rel_dir, "report_ecomm_*.xlsx")))
    if not reports:
        raise RuntimeError("Nenhum relatório XLSX encontrado em relatorios/ - execute o teste antes.")
    xlsx = reports[-1]

    # Lê a planilha e pega a última linha (execução mais recente)
    df = pd.read_excel(xlsx)
    if df.empty:
        raise RuntimeError(f"Relatório vazio: {xlsx}")
    row = df.iloc[-1].to_dict()

    # Cria documento
    doc = Document()
    doc.add_heading("Relatório Executivo - Experiência de Compra Renault", level=1)
    doc.add_paragraph(f"Data de execução: {row.get('Data', '')}")
    doc.add_paragraph(f"URL: {row.get('URL', '')}")

    # KPIs principais
    doc.add_heading("KPIs", level=2)
    kpis = [
        ("StatusImagens", row.get("StatusImagens")),
        ("QtdImagensVeiculoVisiveis", row.get("QtdImagensVeiculoVisiveis")),
        ("QtdImagensQuebradas", row.get("QtdImagensQuebradas")),
        ("StatusTextos", row.get("StatusTextos")),
        ("StatusCompra", row.get("StatusCompra")),
        ("TituloPagina", row.get("TituloPagina")),
    ]
    for k, v in kpis:
        doc.add_paragraph(f"- {k}: {v}")

    # Detalhes
    doc.add_heading("Detalhes", level=2)
    doc.add_paragraph(f"Imagens: {row.get('DetalhesImagens', '')}")
    doc.add_paragraph(f"Textos: {row.get('DetalhesTextos', '')}")
    doc.add_paragraph(f"Compra: {row.get('DetalhesCompra', '')}")

    # Screenshots
    doc.add_heading("Evidências (Screenshots)", level=2)
    for key in ["ScreenshotHome", "ScreenshotStep1", "ScreenshotStep2", "ScreenshotStep3"]:
        path = row.get(key)
        if isinstance(path, str) and path and os.path.exists(path) and path.lower().endswith(".png"):
            doc.add_paragraph(key)
            try:
                doc.add_picture(path, width=Inches(6))
            except Exception:
                # Se não conseguir inserir a imagem, apenas registra o caminho
                doc.add_paragraph(f"(Não foi possível inserir a imagem) {path}")
        elif isinstance(path, str) and path:
            doc.add_paragraph(f"{key}: {path}")

    # Artefatos
    doc.add_heading("Artefatos", level=2)
    for key in ["Trace", "ConsoleLogs", "ImagensExemplo", "ImagensQuebradasExemplo"]:
        val = row.get(key)
        doc.add_paragraph(f"- {key}: {val}")

    # Salva documento
    out = os.path.join(rel_dir, f"relatorio_executivo_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.docx")
    doc.save(out)
    print(f"Relatório executivo gerado: {out}")


if __name__ == "__main__":
    main()
