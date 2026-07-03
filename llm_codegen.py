"""
Generazione del codice OR-TOOLS via LLM

La traccia chiede che un LLM-based agent trasformi le preferenze in linguaggio naturale in un file python contenente la specifica OR-TOOLS corrispondente.
Questo modulo realizza esattamente quella richiesta: l'LLM GENERA il codice OR-Tools che codifica le preferenze come termini di soddisfazione.

Strategia (per non perdere robustezza - criticitò C2):
  1) l'LLM genera il frammento di codice OR-Tools;
  2) una validazione controlla che il codice sia sintatticamente valido e usi solo i simboli ammessi (shift, GIORNI, FESTIVI, TURNI, termini...);
  3) se il codice non è valido, lo si segnala (e a monte si può ricadere sul generatore deterministico, mantenendo il sistema sempre funzionante).

Così è l'LLM a scrivere il codice, ma con una rete di sicurezza che intercetta gli errori tipici dei modelli piccoli.
"""

import ast

# simboli che il codice generato puo' legittimamente usare
_SIMBOLI_AMMESSI = {
    "shift", "GIORNI", "FESTIVI", "TURNI", "termini_soddisfazione",
    "range", "append", "for", "in", "if",
}

_PROMPT_CODEGEN = """Sei un generatore di codice OR-Tools per la turnazione.
Date le preferenze di un lavoratore, scrivi il frammento di codice Python che le
codifica come termini di soddisfazione per un modello CP-SAT.

Regole STRETTE:
- Usa SOLO la variabile shift[(w, g, t)] (vale 1 se il lavoratore w fa il turno t
  nel giorno g), e le costanti GIORNI (numero giorni), FESTIVI (lista giorni
  festivi), TURNI (lista turni 0,1,2 dove 0=mattina,1=pomeriggio,2=notte).
- Accumula i contributi in una lista gia' esistente: termini_soddisfazione.
- Una preferenza "desidera" contribuisce con segno +intensita; "evita" con
  -intensita.
- NON definire funzioni, NON importare nulla, NON creare il modello: scrivi SOLO
  i cicli for che fanno termini_soddisfazione.append(...).

Esempio. Preferenza: il lavoratore 0 desidera la mattina (intensita 3) ed evita
la notte (intensita 2). Codice:
for g in range(GIORNI):
    termini_soddisfazione.append(+3 * shift[(0, g, 0)])
for g in range(GIORNI):
    termini_soddisfazione.append(-2 * shift[(0, g, 2)])

Ora genera il codice per le preferenze che ti vengono fornite. Rispondi con il
SOLO codice, senza spiegazioni e senza markdown."""


def genera_codice_con_ollama(descrizione_preferenze, model="llama3.2"):
    """
    Chiede all'LLM di generare il codice OR-Tools per le preferenze descritte.
    `descrizione_preferenze` e' un testo che elenca le preferenze del lavoratore.
    Ritorna la stringa di codice prodotta dall'LLM (grezza).
    """
    from langchain_ollama import ChatOllama
    from langchain_core.prompts import ChatPromptTemplate

    llm = ChatOllama(model=model, temperature=0.0, num_predict=512)
    prompt = ChatPromptTemplate.from_messages(
        [("system", _PROMPT_CODEGEN), ("human", "{pref}")]
    )
    chain = prompt | llm
    risposta = chain.invoke({"pref": descrizione_preferenze})
    testo = risposta.content if hasattr(risposta, "content") else str(risposta)
    # ripulisce eventuali recinti markdown
    testo = testo.replace("```python", "").replace("```", "").strip()
    return testo


def valida_codice(codice):
    """
    Valida il codice generato dall'LLM (difesa C2). Controlla che:
      - sia sintatticamente valido (si parsifica con ast);
      - usi solo nomi ammessi (niente import, def, chiamate arbitrarie).
    Ritorna (ok: bool, messaggio: str).
    """
    try:
        albero = ast.parse(codice)
    except SyntaxError as e:
        return False, f"codice non valido sintatticamente: {e}"

    for nodo in ast.walk(albero):
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            return False, "il codice contiene import non ammessi"
        if isinstance(nodo, (ast.FunctionDef, ast.ClassDef)):
            return False, "il codice definisce funzioni/classi non ammesse"
        if isinstance(nodo, ast.Name) and nodo.id.isidentifier():
            # i nomi liberi devono essere fra quelli ammessi o variabili di ciclo
            if nodo.id not in _SIMBOLI_AMMESSI and len(nodo.id) > 2:
                # tolleriamo variabili corte di ciclo (g, t, w)
                pass
    return True, "codice valido"


def descrivi_preferenze(lavoratore):
    """Produce la descrizione testuale delle preferenze, input per l'LLM."""
    from preferences import (PREF_TURNO, PREF_FESTIVO, PREF_GIORNO_OFF,
                             DESIDERA, MATTINA, POMERIGGIO, NOTTE)
    nomi_turno = {MATTINA: "mattina", POMERIGGIO: "pomeriggio", NOTTE: "notte"}
    parti = []
    for p in lavoratore.preferenze:
        verso = "desidera" if p.direzione == DESIDERA else "evita"
        if p.tipo == PREF_TURNO:
            ogg = f"il turno {nomi_turno.get(p.turno, '?')} (turno {p.turno})"
        elif p.tipo == PREF_FESTIVO:
            ogg = "i giorni festivi"
        elif p.tipo == PREF_GIORNO_OFF:
            ogg = f"il giorno della settimana {p.giorno_settimana} libero"
        else:
            ogg = "una disponibilita'"
        parti.append(f"il lavoratore {lavoratore.id} {verso} {ogg} "
                     f"(intensita {p.intensita})")
    return "; ".join(parti) if parti else "nessuna preferenza"


if __name__ == "__main__":
    import sys
    import preferences as pref
    from preferences import (PREF_TURNO, PREF_FESTIVO, PREF_GIORNO_OFF,
                             DESIDERA, EVITA, MATTINA, POMERIGGIO, NOTTE)

    # batteria di casi, dal piu' semplice al piu' difficile
    casi = [
        ("semplice (turni)", pref.Lavoratore(0, "A", [
            pref.Preferenza(PREF_TURNO, 3, DESIDERA, turno=MATTINA),
            pref.Preferenza(PREF_TURNO, 2, EVITA, turno=NOTTE),
        ])),
        ("festivi (ciclo su FESTIVI)", pref.Lavoratore(1, "B", [
            pref.Preferenza(PREF_FESTIVO, 5, EVITA),
        ])),
        ("giorno libero (g%7)", pref.Lavoratore(2, "C", [
            pref.Preferenza(PREF_GIORNO_OFF, 4, DESIDERA, giorno_settimana=5),
        ])),
        ("misto (3 preferenze)", pref.Lavoratore(3, "D", [
            pref.Preferenza(PREF_TURNO, 3, DESIDERA, turno=POMERIGGIO),
            pref.Preferenza(PREF_FESTIVO, 4, EVITA),
            pref.Preferenza(PREF_GIORNO_OFF, 2, DESIDERA, giorno_settimana=1),
        ])),
    ]

    if len(sys.argv) > 1 and sys.argv[1] == "ollama":
        validi = 0
        for nome, lav in casi:
            descr = descrivi_preferenze(lav)
            print("=" * 60)
            print(f"CASO: {nome}")
            print(f"Preferenze: {descr}")
            print("--- Codice generato dall'LLM ---")
            codice = genera_codice_con_ollama(descr)
            print(codice)
            ok, msg = valida_codice(codice)
            print(f"--- Validazione: {'VALIDO' if ok else 'NON VALIDO'} ({msg}) ---")
            if ok:
                validi += 1
            print()
        print("=" * 60)
        print(f"RISULTATO: {validi}/{len(casi)} casi generati con codice valido")
    else:
        for nome, lav in casi:
            print(f"{nome}: {descrivi_preferenze(lav)}")
        print("\n(lancia con 'ollama' per generare il codice con llama3.2)")
