"""Pipeline 17: Compactação Zstandard (.tar.zst) e Publicação no Hugging Face Hub.

Prepara os 3 artefatos oficiais de distribuição para o dataset jpsamarino/OpenAddrBR:
1. sgeobr.db (Banco de dados relacional e geoespacial SQLite)
2. tantivy.tar.zst (Índices textuais do Tantivy com n-gramas 2-4)
3. usearch_v2.tar.zst (Índices vetoriais HNSW do USearch)

Utiliza compressão multi-threaded Zstandard de alta velocidade (nível 1).
"""

import argparse
import os
import tarfile
import time
from pathlib import Path

import zstandard as zstd
from huggingface_hub import HfApi

from utils.config import DATA_DIR, EXPORTS_DIR

SQLITE_PATH = DATA_DIR / "sgeobr.db"
TANTIVY_DIR = DATA_DIR / "tantivy"
USEARCH_DIR = DATA_DIR / "usearch_v2"
DEFAULT_REPO_ID = "jpsamarino/OpenAddrBR"


def compress_directory(input_dir: Path, output_file: Path, arcname: str) -> float:
    """Compacta um diretório completo em formato .tar.zst usando zstandard multithread."""
    if not input_dir.exists():
        raise FileNotFoundError(f"Diretório de origem não encontrado: {input_dir}")

    output_file.parent.mkdir(parents=True, exist_ok=True)
    if output_file.exists():
        output_file.unlink()

    print(f"\n  -> Compactando '{input_dir.name}' para '{output_file.name}'...")
    start = time.perf_counter()

    with open(output_file, "wb") as fout:
        cctx = zstd.ZstdCompressor(level=1, threads=-1)
        with cctx.stream_writer(fout, closefd=False) as zst_writer:
            with tarfile.open(fileobj=zst_writer, mode="w|") as tar:
                tar.add(str(input_dir), arcname=arcname)

    size_mb = output_file.stat().st_size / (1024**2)
    elapsed = time.perf_counter() - start
    print(f"     [OK] {arcname}: {size_mb:.1f} MB gerados em {elapsed:.1f}s!")
    return size_mb


def run_export(
    compress_only: bool = True,
    repo_id: str = DEFAULT_REPO_ID,
    token: str | None = None,
) -> None:
    t0 = time.time()
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("  PIPELINE 17: EXPORTAÇÃO E EMPACOTAMENTO HUGGING FACE (OpenAddrBR)")
    print(f"  Diretório de Exportação: {EXPORTS_DIR}")
    print(f"  Repositório Alvo:       {repo_id}")
    print("=" * 70)

    # 1. Compactação dos artefatos
    tantivy_archive = EXPORTS_DIR / "tantivy.tar.zst"
    usearch_archive = EXPORTS_DIR / "usearch_v2.tar.zst"

    if TANTIVY_DIR.exists():
        compress_directory(TANTIVY_DIR, tantivy_archive, "tantivy")
    else:
        print(
            f"  [AVISO] Diretório Tantivy não encontrado em {TANTIVY_DIR}. Execute o Pipeline 15."
        )

    if USEARCH_DIR.exists():
        compress_directory(USEARCH_DIR, usearch_archive, "usearch_v2")
    else:
        print(
            f"  [AVISO] Diretório USearch não encontrado em {USEARCH_DIR}. Execute o Pipeline 16."
        )

    # 2. Resumo dos artefatos prontos
    print("\n" + "=" * 70)
    print("  RESUMO DOS ARTEFATOS OFICIAIS DE DISTRIBUIÇÃO:")
    print("=" * 70)
    for p in [SQLITE_PATH, tantivy_archive, usearch_archive]:
        if p.exists():
            print(f"  - {p.name:<20}: {p.stat().st_size / (1024**2):>9.1f} MB ({p})")
        else:
            print(f"  - {p.name:<20}: [NÃO GERADO]")

    # 3. Upload para Hugging Face (se solicitado)
    if not compress_only:
        auth_token = token or os.environ.get("HF_TOKEN")
        if not auth_token:
            print(
                "\n  [AVISO] Token do Hugging Face não informado (--token ou HF_TOKEN). Upload ignorado."
            )
            return

        print(f"\n  -> Conectando ao Hugging Face Hub (Repo: {repo_id})...")
        api = HfApi(token=auth_token)

        for artifact in [SQLITE_PATH, tantivy_archive, usearch_archive]:
            if artifact.exists():
                print(f"     Subindo {artifact.name}...")
                api.upload_file(
                    path_or_fileobj=str(artifact),
                    path_in_repo=artifact.name,
                    repo_id=repo_id,
                    repo_type="dataset",
                )
                print(f"     [OK] {artifact.name} publicado com sucesso!")

    print("\n" + "=" * 70)
    print(f"  [SUCESSO] Pipeline 17 concluído em {time.time() - t0:.1f}s!")
    print("=" * 70)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Exporta e empacota os artefatos do SGeoBR para Hugging Face."
    )
    parser.add_argument(
        "--compress-only",
        action="store_true",
        default=True,
        help="Apenas compacta os arquivos locais",
    )
    parser.add_argument(
        "--upload",
        dest="compress_only",
        action="store_false",
        help="Realiza o upload para o Hugging Face",
    )
    parser.add_argument(
        "--repo-id",
        type=str,
        default=DEFAULT_REPO_ID,
        help="ID do repositório Hugging Face",
    )
    parser.add_argument(
        "--token", type=str, default=None, help="Token de autenticação Hugging Face"
    )

    args = parser.parse_args()
    run_export(compress_only=args.compress_only, repo_id=args.repo_id, token=args.token)


if __name__ == "__main__":
    main()
