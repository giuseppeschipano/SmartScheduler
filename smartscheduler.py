"""
PIPELINE END-TO-END

Il sistema completo: dalle preferenze in linguaggio naturale allo schedule equo.

Mettiamo insieme tutti i pezzi costruiti:
  - llm_preferences : estrazione preferenze dal linguaggio naturale (LLM)
  - core            : modello CP-SAT con i vincoli hard
  - fairness        : leximin (max-min lessicografico)
  - verifier        : verifica finale di legalità
  - preferences     : scoring della soddisfazione

Generiamo anche lo schedule finale stampato in forma leggibile (tabella lavoratori x giorni) e le soddisfazioni.
"""

import sys
from core import GIORNI, NOMI_TURNO, MATTINA, POMERIGGIO, NOTTE, FESTIVI
from llm_preferences import costruisci_lavoratore
import preferences as pref
from fairness import leximin
from verifier import verifica
from cp_model_generator import salva_cp_model


# Input: lavoratori descritti in LINGUAGGIO NATURALE
def leggi_input(nomefile):
    """
    Legge le preferenze da un file di testo esterno.
    Le righe che iniziano con # sono commenti. Ritorna lista di (id, nome, frase).
    """
    descrizioni = []
    with open(nomefile, "r", encoding="utf-8") as f:
        for riga in f:
            riga = riga.strip()
            if not riga or riga.startswith("#"):
                continue
            parti = riga.split(";", 2)
            if len(parti) == 3:
                wid, nome, frase = parti
                descrizioni.append((int(wid), nome.strip(), frase.strip()))
    return descrizioni



# Fase 1: dalle frasi ai Lavoratori (via LLM)
def estrai_lavoratori(caso, backend):
    if caso == "A":
        descrizioni = leggi_input("input_caso_A.txt")
        n_tot, n_standard, n_spec = 13, 13, 0
    else:
        descrizioni = leggi_input("input_caso_B.txt")
        n_tot, n_standard, n_spec = 20, 13, 7

    print(f"\n[Fase 1] Estrazione preferenze dal linguaggio naturale (backend={backend})")
    lavoratori = []
    frasi_originali = {}   # id -> frase NL (per l'output)
    ids_con_descrizione = set()
    for wid, nome, frase in descrizioni:
        lav = costruisci_lavoratore(wid, nome, frase, backend=backend)
        lavoratori.append(lav)
        frasi_originali[wid] = frase
        ids_con_descrizione.add(wid)
        prefs_str = ", ".join(
            f"{p.tipo}{'+' if p.direzione>0 else '-'}(i{p.intensita})"
            for p in lav.preferenze
        ) or "nessuna"
        print(f"   {nome}: {prefs_str}")

    for wid in range(n_tot):
        if wid not in ids_con_descrizione:
            nome = f"W{wid}" if caso == "A" else (
                f"Std{wid}" if wid < 13 else f"Spec{wid}")
            lavoratori.append(pref.Lavoratore(wid, nome, []))

    lavoratori.sort(key=lambda l: l.id)
    return lavoratori, n_standard, n_spec, frasi_originali


# Stampa dello schedule
def stampa_schedule(assign, lavoratori, n_mostra=6):
    """Tabella lavoratori x giorni (mostra i primi n_mostra lavoratori in console)."""
    simbolo = {MATTINA: "M", POMERIGGIO: "P", NOTTE: "N", None: "."}
    print("\n[Schedule finale] (M=mattina P=pomeriggio N=notte .=riposo)")
    intest = "       " + "".join(f"{g%10}" for g in range(GIORNI))
    print(intest)
    festivi_riga = "       " + "".join("*" if g in FESTIVI else " " for g in range(GIORNI))
    print(festivi_riga + "   (* = festivo)")
    for lav in lavoratori[:n_mostra]:
        riga = "".join(simbolo[assign.get((lav.id, g))] for g in range(GIORNI))
        print(f"  {lav.nome:5s} {riga}")
    if len(lavoratori) > n_mostra:
        print(f"  ... e altri {len(lavoratori)-n_mostra} lavoratori "
              f"(schedule completo salvato su file)")


def _statistiche_lavoratore(assign, lav):
    """Conta turni, notti, festivi lavorati e ore totali di un lavoratore."""
    from core import ORE, CARICO_25
    turni = notti = festivi = ore = carico = 0
    for g in range(GIORNI):
        t = assign.get((lav.id, g))
        if t is not None:
            turni += 1
            ore += ORE[t]
            carico += CARICO_25[t]
            if t == NOTTE:
                notti += 1
            if g in FESTIVI:
                festivi += 1
    return turni, notti, festivi, ore, carico


def salva_output_completo(assign, lavoratori, sodd, caso, info, frasi=None, nomefile=None):
    """
    Genera il DELIVERABLE: schedule completo di TUTTI i lavoratori + statistiche
    + soddisfazioni + le preferenze originali estratte, su file di testo.
    """
    if nomefile is None:
        nomefile = f"output_schedule_caso_{caso}.txt"
    if frasi is None:
        frasi = {}
    simbolo = {MATTINA: "M", POMERIGGIO: "P", NOTTE: "N", None: "."}
    righe = []
    righe.append("=" * 72)
    righe.append(f"SMARTSCHEDULER - SCHEDULE FINALE - CASO {caso}")
    righe.append("Orizzonte: 7 dicembre 2026 - 6 gennaio 2027 (31 giorni)")
    righe.append("Turni: M=mattina(8-14) P=pomeriggio(14-20) N=notte(20-8) .=riposo")
    righe.append("=" * 72)

    # sezione preferenze: frase NL -> preferenze estratte dall'LLM
    righe.append("")
    righe.append("-" * 72)
    righe.append("PREFERENZE ESPRESSE (linguaggio naturale -> estrazione LLM)")
    righe.append("-" * 72)
    nomi_tipo = {"turno": "turno", "festivo": "festivi",
                 "giorno_off": "giorno libero", "disponibilita": "disponibilita"}
    nomi_turno = {MATTINA: "mattina", POMERIGGIO: "pomeriggio", NOTTE: "notte"}
    for lav in lavoratori:
        if lav.id in frasi:
            righe.append(f"  {lav.nome}: \"{frasi[lav.id]}\"")
            if not lav.preferenze:
                righe.append("      -> nessuna preferenza estratta")
            for p in lav.preferenze:
                verso = "desidera" if p.direzione > 0 else "evita"
                dett = nomi_tipo.get(p.tipo, p.tipo)
                if p.tipo == "turno":
                    dett = f"turno {nomi_turno.get(p.turno, '?')}"
                righe.append(f"      -> {verso} {dett} (intensita' {p.intensita})")

    # intestazione giorni
    righe.append("")
    righe.append("       " + "".join(f"{g%10}" for g in range(GIORNI)))
    righe.append("       " + "".join("*" if g in FESTIVI else " " for g in range(GIORNI))
                 + "   (* = giorno festivo)")

    # tabella di TUTTI i lavoratori
    for lav in lavoratori:
        riga = "".join(simbolo[assign.get((lav.id, g))] for g in range(GIORNI))
        tipo = ""
        if caso == "B":
            tipo = " [SPEC]" if lav.id >= 13 else " [std]"
        righe.append(f"  {lav.nome:7s}{tipo:7s} {riga}")

    # statistiche per lavoratore
    righe.append("")
    righe.append("-" * 72)
    righe.append("STATISTICHE PER LAVORATORE")
    righe.append("-" * 72)
    righe.append(f"  {'Nome':8s} {'turni':>6s} {'notti':>6s} {'festivi':>8s} "
                 f"{'ore':>5s} {'carico':>7s} {'soddisf':>8s}")
    for lav in lavoratori:
        turni, notti, festivi, ore, carico = _statistiche_lavoratore(assign, lav)
        s = sodd.get(lav.id, 1.0)
        righe.append(f"  {lav.nome:8s} {turni:6d} {notti:6d} {festivi:8d} "
                     f"{ore:5d} {carico:7d} {s:8.3f}")

    # riepilogo equità
    con_pref = [sodd[l.id] for l in lavoratori if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    righe.append("")
    righe.append("-" * 72)
    righe.append("RIEPILOGO EQUITA' (lavoratori con preferenze)")
    righe.append("-" * 72)
    if con_pref:
        righe.append(f"  Soddisfazione minima garantita: {min(con_pref):.3f}")
        righe.append(f"  Soddisfazione media:            {sum(con_pref)/len(con_pref):.3f}")
        righe.append(f"  Soddisfazione massima:          {max(con_pref):.3f}")

    testo = "\n".join(righe)
    with open(nomefile, "w", encoding="utf-8") as f:
        f.write(testo)
    print(f"\n[Output] Schedule completo salvato in: {nomefile}")
    return nomefile


# Pipeline completa
def esegui(caso="A", backend="finto", time_limit=90):
    print("=" * 64)
    print(f"SMARTSCHEDULER - Pipeline end-to-end - Caso {caso}")
    print("=" * 64)

    # Fase 1: NL -> preferenze
    lavoratori, n_std, n_spec, frasi = estrai_lavoratori(caso, backend)

    # Fase 2+3+4: leximin (genera schedule, ottimizza equita')
    print(f"\n[Fasi 2-4] Generazione e ottimizzazione equa (leximin)...")
    assign, sodd, livelli, info = leximin(
        lavoratori, caso=caso, n_standard=n_std, n_specializzati=n_spec,
        time_limit=time_limit, verbose=True,
    )

    # Verifica finale di legalita'
    print(f"\n[Verifica] Controllo legalita' dello schedule finale...")
    if not assign:
        print("   ERRORE: il solver non ha prodotto uno schedule (probabile")
        print("   sovravincolo da preferenze incoerenti). Schedule non disponibile.")
        return assign, sodd
    violazioni = verifica(assign, info)
    if not violazioni:
        print("   OK: schedule LEGALE su tutti i vincoli hard.")
    else:
        print(f"   ATTENZIONE: {len(violazioni)} violazioni!")
        for v in violazioni[:5]:
            print("    -", v)

    # Output a console (parziale) e su file (completo - il deliverable)
    stampa_schedule(assign, lavoratori)
    salva_output_completo(assign, lavoratori, sodd, caso, info, frasi)

    # Genera anche il cp_model OR-Tools parziale delle preferenze (deliverable traccia)
    nome_cp, _ = salva_cp_model(lavoratori, caso)
    print(f"[Output] cp_model OR-Tools delle preferenze salvato in: {nome_cp}")

    print("\n[Soddisfazioni finali] (lavoratori con preferenze)")
    for lav in lavoratori:
        if pref.range_teorico(lav)[0] != pref.range_teorico(lav)[1]:
            print(f"   {lav.nome}: {sodd[lav.id]:.3f}")
    con_pref = [sodd[l.id] for l in lavoratori if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    if con_pref:
        print(f"\n   Soddisfazione MINIMA garantita: {min(con_pref):.3f}")
        print(f"   Soddisfazione media:             {sum(con_pref)/len(con_pref):.3f}")

    return assign, sodd


if __name__ == "__main__":
    caso = sys.argv[1] if len(sys.argv) > 1 else "A"
    backend = sys.argv[2] if len(sys.argv) > 2 else "finto"
    esegui(caso=caso, backend=backend)