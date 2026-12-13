#!/bin/bash
# Uitgevoerd door de remote-exec provisioner in main.tf. Gaat uit van Ubuntu. Verwacht
# GRFICS_SIEM ("yes"/"no") als omgevingsvariabele. Draait en levert een werkende GRFICSv3
# op Educloud; bevestigd door de opname van 2026-11-17 (zie docs/methodologie.md).
#
# Test eerst, apart en vroeg, of CloudStack's netwerk getagd VLAN-verkeer + macvlan toelaat
# op de guest-NIC. GRFICSv3's eigen docker-compose.yml heeft dit nodig voor de twee
# ICS-netwerken (b-ics-net, c-dmz-net). Lukt dit niet, dan heeft de rest van dit script geen
# zin, en wil je dat in een duidelijke foutmelding zien, niet begraven in een mislukte
# docker-compose-up na tien minuten wachten.
#
# Terraform zet elke regel van dit script in je terminal, ook de voortgangsbalken van apt en docker compose pull, die
# zichzelf overschrijven; naast het script op de andere VM werd dat een onleesbare brij (2026-12-13). Daarom één regel
# per stap, en de details in een logbestand. Gaat een stap mis, dan komen de laatste regels van dat log in beeld.
set -euo pipefail

GRFICS_SIEM="${GRFICS_SIEM:-no}"
LOG="${HOME}/cydes-grfics.log"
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

wait_boot() { sudo cloud-init status --wait || true; }
packages() {
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -y &&
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg git iproute2 vlan
}
step "Wachten tot de VM klaar is met opstarten" wait_boot
step "Pakketten installeren" packages

IFACE=$(ip -o route get 1.1.1.1 | awk '{for (i=1;i<=NF;i++) if ($i=="dev") print $(i+1)}')
sudo modprobe 8021q || true

echo "• Testen of het netwerk van Educloud VLAN en macvlan toelaat (op ${IFACE})"
if ! sudo ip link add link "${IFACE}" name "${IFACE}.95" type vlan id 95 2>/tmp/vlan_test.err; then
  echo "  FOUT: kan geen VLAN-subinterface aanmaken op ${IFACE}."
  sed 's/^/    /' /tmp/vlan_test.err
  echo "  GRFICSv3's macvlan-netwerken hebben getagd VLAN-verkeer op de guest-NIC nodig. CloudStack's"
  echo "  virtuele switch laat dat hier kennelijk niet door. De rest van dit script draait daarom niet."
  exit 42
fi
if ! sudo ip link add link "${IFACE}.95" name test-macvlan0 type macvlan mode bridge 2>/tmp/macvlan_test.err; then
  echo "  FOUT: VLAN-subinterface lukt, macvlan erbovenop niet."
  sed 's/^/    /' /tmp/macvlan_test.err
  sudo ip link delete "${IFACE}.95"
  exit 43
fi
sudo ip link delete test-macvlan0
sudo ip link delete "${IFACE}.95"

# Docker, zelfde officiele-repo-methode als bij de andere VM's. In een functie met &&: binnen "if ! ..." van step geldt
# set -e niet, dus elke opdracht moet zelf de keten stoppen.
install_docker() {
  sudo install -m 0755 -d /etc/apt/keyrings &&
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc &&
    sudo chmod a+r /etc/apt/keyrings/docker.asc &&
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" |
    sudo tee /etc/apt/sources.list.d/docker.list &&
    sudo DEBIAN_FRONTEND=noninteractive apt-get update -y &&
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
}
step "Docker installeren" install_docker

fetch_grfics() { sudo mkdir -p /opt/grfics && sudo git clone --depth 1 https://github.com/Fortiphyd/GRFICSv3.git /opt/grfics; }
step "GRFICSv3 ophalen" fetch_grfics
cd /opt/grfics

# De compose gebruikt letterlijk "eth0" als macvlan-parent (met het commentaar erbij: "replace
# eth0 with your actual host NIC"); hier is dat niet per se eth0.
sudo sed -i "s/eth0\./${IFACE}./g" docker-compose.yml

# router verwacht een echt gegenereerd secret op de plek van de letterlijke placeholder-tekst.
sudo sed -i "s/FWUI_SECRET_KEY=some-long-secret-you-generate/FWUI_SECRET_KEY=$(openssl rand -hex 32)/" docker-compose.yml

PROFILE=()
if [ "${GRFICS_SIEM}" = "yes" ]; then
  PROFILE=(--profile siem)
fi
# De gepubliceerde fortiphyd/grfics-* images, geen lokale build. --quiet: zonder voortgangsbalken.
step "De images van GRFICSv3 ophalen (een paar minuten)" sudo docker compose "${PROFILE[@]}" pull --quiet
step "GRFICSv3 starten" sudo docker compose "${PROFILE[@]}" up -d --quiet-pull

echo "• Klaar: GRFICSv3 draait, alleen op interne poorten. Status: cd /opt/grfics && sudo docker compose ps. Details: ${LOG}"
