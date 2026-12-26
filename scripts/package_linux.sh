#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-$(python3 -c 'import editorial_config; print(editorial_config.APP_VERSION)')}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "Packaging Editorial v${VERSION} for Linux x86_64..."
rm -rf dist/Editorial build release/Editorial-*-linux-*.tar.gz
mkdir -p release

SPACY_MODEL_DIR="$(python3 -c 'import en_core_web_sm, pathlib; print(pathlib.Path(en_core_web_sm.__file__).resolve().parent)')"
SPELL_RES_DIR="$(python3 -c 'import spellchecker, pathlib; print(pathlib.Path(spellchecker.__file__).resolve().parent / "resources")')"

python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name Editorial \
  --add-data "assets:assets" \
  --add-data "help:help" \
  --add-data "cliches.txt:." \
  --add-data "redundancies.txt:." \
  --add-data "word_confusions.json:." \
  --add-data "LICENSE:." \
  --add-data "THIRD_PARTY_LICENSES.txt:." \
  --add-data "${SPACY_MODEL_DIR}:en_core_web_sm" \
  --add-data "${SPELL_RES_DIR}:spellchecker/resources" \
  --collect-all docx \
  --hidden-import en_core_web_sm \
  --hidden-import regex._regex \
  editorial.py

cp -f cliches.txt redundancies.txt word_confusions.json LICENSE THIRD_PARTY_LICENSES.txt dist/Editorial/

ARCHIVE="release/Editorial-${VERSION}-linux-x86_64.tar.gz"
tar -C dist -czf "$ARCHIVE" Editorial
(cd release && sha256sum "$(basename "$ARCHIVE")" > SHA256SUMS-linux.txt)
echo "Built $ARCHIVE"
