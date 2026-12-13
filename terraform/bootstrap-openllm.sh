#!/bin/bash
# Zet Ollama en de benchmark op de VM. Uitgevoerd door de remote-exec provisioner in main.tf, nadat de bestanden in
# /tmp/cydes staan. Gaat uit van Ubuntu. Verwacht OLLAMA_MODELS: modelnamen gescheiden door komma's.
# Mag vaker draaien: bij andere modellen of een gewijzigde benchmark draait Terraform het opnieuw.
#
# Terraform zet elke regel van dit script in je terminal, ook voortgangsbalken die zichzelf overschrijven (apt,
# ollama pull); naast het script op de GRFICS-VM werd dat een onleesbare brij (2026-12-13). Daarom één regel per stap,
# en de details in een logbestand op de VM. Gaat een stap mis, dan komen de laatste regels van dat log in beeld.
set -euo pipefail

OLLAMA_MODELS="${OLLAMA_MODELS:-qwen3.5:4b-q4_K_M}"
LOG=/var/log/cydes-bootstrap.log
: > "${LOG}"

step() {
  local what="$1"
  shift
  echo "• ${what}"
  if ! "$@" >> "${LOG}" 2>&1; then
    echo "  FOUT bij: ${what}. De laatste regels van ${LOG} op deze VM:"
    tail -n 15 "${LOG}" | sed 's/^/    /'
    exit 1
  fi
}

# Cloud-init doet bij de eerste start zelf nog apt-get; zonder wachten botst dat op de apt-lock. "|| true": cloud-init
# kan een niet-nul status geven voor een onschuldige waarschuwing terwijl het wel klaar is.
wait_boot() { cloud-init status --wait || true; }
packages() {
  DEBIAN_FRONTEND=noninteractive apt-get update -y &&
    DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip curl
}
step "Wachten tot de VM klaar is met opstarten" wait_boot
step "Pakketten installeren" packages

# Het installatiescript van Ollama zelf; het zet ook de dienst ollama.service neer. Zonder GPU draait alles op de CPU.
# Niet vast op een versie: de benchmark legt de versie die er staat vast bij elke meting.
if ! command -v ollama > /dev/null; then
  install_ollama() { curl -fsSL https://ollama.com/install.sh | sh; }
  step "Ollama installeren" install_ollama
fi
step "Ollama starten" systemctl enable --now ollama

# Even wachten tot de dienst antwoordt; direct na het starten weigert hij nog verbindingen.
wait_ollama() {
  for _ in $(seq 30); do
    curl -fsS http://127.0.0.1:11434/api/version && return 0
    sleep 2
  done
  return 1
}
step "Wachten tot Ollama antwoordt" wait_ollama

IFS=',' read -ra MODELS <<< "${OLLAMA_MODELS}"
for model in "${MODELS[@]}"; do
  step "Model ophalen: ${model} (een paar minuten)" ollama pull "${model}"
done

install_bench() {
  mkdir -p /opt/cydes/results && rm -rf /opt/cydes/bench &&
    mv /tmp/cydes/bench /opt/cydes/bench && mv /tmp/cydes/requirements.txt /opt/cydes/requirements.txt &&
    { [ -x /opt/cydes/venv/bin/python ] || python3 -m venv /opt/cydes/venv; } &&
    /opt/cydes/venv/bin/pip install --quiet --upgrade pip &&
    /opt/cydes/venv/bin/pip install --quiet -r /opt/cydes/requirements.txt &&
    chown -R ubuntu:ubuntu /opt/cydes
}
step "De benchmark neerzetten in /opt/cydes" install_bench

echo "• Klaar: Ollama $(ollama --version 2>/dev/null | awk '{print $NF}'), met ${OLLAMA_MODELS}. Details: ${LOG}"
