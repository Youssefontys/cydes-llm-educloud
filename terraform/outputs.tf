# De naam is gebleven, maar het is geen adres op internet: het source-NAT-adres van het netwerk op Educloud, een adres
# op het netwerk van Fontys, alleen bereikbaar via de VPN.
output "public_ip" {
  description = "Het adres van het netwerk op Educloud (via de VPN): SSH op poort 22 gaat naar de VM met Ollama, op 2222 naar GRFICS."
  value       = cloudstack_network.isolated.source_nat_ip_address
}

# Zijn dit nieuwe VM's, dan hebben ze nieuwe SSH-sleutels op een oud adres; deploy.py haalt dan de oude uit known_hosts.
output "vm_ids" {
  value = join(",", concat([cloudstack_instance.openllm.id], [for vm in cloudstack_instance.grficstest : vm.id]))
}

output "ollama_models" {
  description = "De modellen die op de VM staan; deployment.py bench stelt ze voor."
  value       = var.ollama_models
}

output "ssh_private_key_path" {
  value = var.ssh_private_key_path
}

output "grfics" {
  value = var.enable_grfics
}
