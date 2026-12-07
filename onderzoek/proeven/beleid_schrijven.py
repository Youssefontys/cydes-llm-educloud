"""Idee 1 zonder medestudent (2026-12-06): een andere schrijver voor het rommelige beleid.

De drie rommelige teksten in data/beleid/ schreef Claude, die weet wat de modellen kunnen lezen. Hier schrijft
Qwen3.5 9B het beleid op, alleen uit de regels als JSON, in een stijl die we per tekst noemen. Wij lezen daarna na of
de tekst klopt (elke afwijking wordt genoteerd, niet stil verbeterd), en laten de modellen de tekst weer omzetten in
regels, net als bij de andere rommelige teksten.

    python onderzoek/proeven/beleid_schrijven.py --out-dir data/beleid-ai"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from bench import datasets, runners  # noqa: E402

STYLES = {
    "overdracht": "een overdrachtsnotitie van een OT-engineer die morgen met verlof gaat en dit snel tussen twee "
                  "storingen door opschrijft: korte zinnen, afkortingen, apparaten met bijnamen die je in een "
                  "lijstje onderaan aan IP-adressen koppelt",
    "wijzigingsverzoek": "een formeel wijzigingsverzoek (change request) aan het change advisory board, met "
                         "achtergrond, de gewenste toegang per apparaat en een paragraaf met wat er ten opzichte van "
                         "een eerdere versie van het verzoek is aangepast",
    "chat": "een chatgesprek in Teams tussen drie collega's van OT-beheer die samen de toegang op een rij zetten, "
            "met een vergissing die later in het gesprek wordt rechtgezet",
}
PROMPT = ("Hieronder staan de Modbus-toegangsregels van een fabrieksnetwerk als JSON. Per server (een IP-adres met een "
          "rol): welke clients erbij mogen en of ze mogen schrijven (write), welke Modbus-functiecodes zijn toegestaan, en "
          "welke registers (map: per tabel het eerste en laatste adres, inclusief). Schrijf deze regels in het "
          "Nederlands op als {style}. Alle feiten moeten kloppen en compleet zijn: elke server, elke client met lees- of "
          "schrijfrecht, elke functiecode en elk adresbereik met begin en eind. Verzin geen extra toegang. Geef alleen "
          "de tekst, zonder uitleg vooraf of achteraf.\n\n{policy}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", default="qwen3.5:9b-q4_K_M")
    parser.add_argument("--guard", default="data/grfics-2026-11-17.json")
    parser.add_argument("--out-dir", default="data/beleid-ai")
    args = parser.parse_args(argv)
    real = datasets.load(args.guard).raw_policy
    policy = json.dumps({"servers": real["servers"]}, indent=1)
    out = pathlib.Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, style in STYLES.items():
        stats = runners.Stats()
        message = runners.chat(args.model, [{"role": "user", "content": PROMPT.format(style=style, policy=policy)}], stats,
                               {"temperature": 0.7, "seed": 1, "num_ctx": 8192, "num_predict": 1800, "think": False})
        text = (message.get("content") or "").strip()
        (out / f"{name}.md").write_text(text + "\n", encoding="utf-8")
        print(f"{name}: {len(text)} tekens, {stats['output_tokens']} tokens, {stats['llm_seconds']:.0f} s", flush=True)


if __name__ == "__main__":
    main()
