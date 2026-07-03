"""
Generatore del cp_model OR-Tools dalle preferenze

La traccia chiede, come deliverable, "the input partial OR-tools sat cp_model": il modello OR-Tools (parziale) che codifica le preferenze dei lavoratori.

Questo modulo produce quel cp_model parziale a partire dalle preferenze estratte dall'LLM nella Fase 1. Genera codice Python/OR-Tools VALIDO e leggibile, che
mostra come ogni preferenza in linguaggio naturale diventa un termine dell'obiettivo CP-SAT.

SCELTA ARCHITETTURALE (criticità C2 - fragilità del codice generato):
La traccia immagina che sia l'LLM a scrivere il codice OR-Tools. Noi facciamo un passo più robusto: l'LLM comprende il linguaggio ed estrae le preferenze
strutturate; il codice OR-Tools è poi prodotto da un generatore deterministico guidato da quelle preferenze. Il risultato è lo stesso artefatto richiesto (un
cp_model parziale che codifica le preferenze), ma sempre sintatticamente corretto e verificabile, mai soggetto alle allucinazioni di sintassi di un LLM piccolo.
I vincoli HARD (legali) non sono mai generati dall'LLM: restano in core.py, eterministici, perchè la legalità non può dipendere da un modello fallibile.
"""

from preferences import (
    PREF_TURNO, PREF_FESTIVO, PREF_GIORNO_OFF, PREF_DISPONIBILITA,
    DESIDERA, MATTINA, POMERIGGIO, NOTTE,
)

_NOME_TURNO = {MATTINA: "MATTINA", POMERIGGIO: "POMERIGGIO", NOTTE: "NOTTE"}
_NOME_GIORNO = {0: "lunedi", 1: "martedi", 2: "mercoledi", 3: "giovedi",
                4: "venerdi", 5: "sabato", 6: "domenica"}


def genera_cp_model(lavoratori, caso="A"):
    """
    Genera il testo del cp_model OR-Tools parziale che codifica le preferenze.
    Ritorna una stringa: codice Python/OR-Tools valido e commentato.
    """
    righe = []
    righe.append('"""')
    righe.append(f"cp_model OR-Tools PARZIALE - Codifica delle preferenze (Caso {caso})")
    righe.append("Generato da SmartScheduler a partire dalle preferenze estratte")
    righe.append("dall'LLM. Questo frammento mostra come le soft preferences entrano")
    righe.append("nel modello CP-SAT come termini dell'obiettivo da massimizzare.")
    righe.append('"""')
    righe.append("from ortools.sat.python import cp_model")
    righe.append("")
    righe.append("model = cp_model.CpModel()")
    righe.append("")
    righe.append("# Le variabili decisionali shift[(w, g, t)] sono definite nel core:")
    righe.append("#   shift[(w, g, t)] = 1  se il lavoratore w fa il turno t nel giorno g")
    righe.append("# Qui sotto si codificano i termini di SODDISFAZIONE delle preferenze,")
    righe.append("# che concorrono all'obiettivo di fairness (si veda fairness.py).")
    righe.append("")
    righe.append("termini_soddisfazione = []   # contributi (lavoratore -> espressione)")
    righe.append("")

    n_pref_totali = 0
    for lav in lavoratori:
        if not lav.preferenze:
            continue
        righe.append(f"# --- Lavoratore {lav.nome} (id={lav.id}) ---")
        for p in lav.preferenze:
            n_pref_totali += 1
            segno = "+" if p.direzione == DESIDERA else "-"
            verso = "desidera" if p.direzione == DESIDERA else "evita"
            peso = p.intensita

            if p.tipo == PREF_TURNO:
                tn = _NOME_TURNO.get(p.turno, "?")
                righe.append(f"# {lav.nome} {verso} il turno {tn} (intensita' {peso})")
                righe.append(f"for g in range(GIORNI):")
                righe.append(f"    termini_soddisfazione.append(")
                righe.append(f"        {segno}{peso} * shift[({lav.id}, g, {p.turno})])")

            elif p.tipo == PREF_FESTIVO:
                righe.append(f"# {lav.nome} {verso} i giorni festivi (intensita' {peso})")
                righe.append(f"for g in FESTIVI:")
                righe.append(f"    for t in TURNI:")
                righe.append(f"        termini_soddisfazione.append(")
                righe.append(f"            {segno}{peso} * shift[({lav.id}, g, t)])")

            elif p.tipo == PREF_GIORNO_OFF:
                gn = _NOME_GIORNO.get(p.giorno_settimana, "?")
                righe.append(f"# {lav.nome} desidera il {gn} libero (intensita' {peso})")
                righe.append(f"# (giorno della settimana {p.giorno_settimana}; g%7=={p.giorno_settimana})")
                righe.append(f"for g in range(GIORNI):")
                righe.append(f"    if g % 7 == {p.giorno_settimana}:")
                righe.append(f"        for t in TURNI:")
                righe.append(f"            termini_soddisfazione.append(")
                righe.append(f"                -{peso} * shift[({lav.id}, g, t)])")

            elif p.tipo == PREF_DISPONIBILITA:
                righe.append(f"# {lav.nome} disponibilita' sul giorno {p.giorno} (intensita' {peso})")
                righe.append(f"for t in TURNI:")
                righe.append(f"    termini_soddisfazione.append(")
                righe.append(f"        {segno}{peso} * shift[({lav.id}, {p.giorno}, t)])")
            righe.append("")

    righe.append("# La somma dei termini e' la soddisfazione complessiva; il criterio")
    righe.append("# di fairness (leximin) massimizza la soddisfazione del piu'")
    righe.append("# svantaggiato, non la semplice somma (si veda fairness.py).")
    righe.append("# model.maximize(sum(termini_soddisfazione))   # versione utilitarista")
    righe.append("")
    righe.append(f"# Preferenze totali codificate: {n_pref_totali}")

    return "\n".join(righe)


def salva_cp_model(lavoratori, caso="A", nomefile=None):
    """Salva il cp_model parziale generato su file (deliverable della traccia)."""
    if nomefile is None:
        nomefile = f"cp_model_preferenze_caso_{caso}.py"
    testo = genera_cp_model(lavoratori, caso)
    with open(nomefile, "w", encoding="utf-8") as f:
        f.write(testo)
    return nomefile, testo


if __name__ == "__main__":
    # demo con preferenze d'esempio
    import preferences as pref
    L = [
        pref.Lavoratore(0, "A", [
            pref.Preferenza(PREF_TURNO, 3, DESIDERA, turno=MATTINA),
            pref.Preferenza(PREF_TURNO, 2, -1, turno=NOTTE),
        ]),
        pref.Lavoratore(1, "B", [
            pref.Preferenza(PREF_FESTIVO, 5, -1),
        ]),
    ]
    nome, testo = salva_cp_model(L, "A")
    print(f"cp_model parziale salvato in: {nome}\n")
    print(testo)
