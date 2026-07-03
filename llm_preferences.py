"""
Fase 1: COMPRENSIONE DEL LINGUAGGIO NATURALE (LLM)

Traduce le preferenze in linguaggio naturale nella struttura 'Preferenza'.

SCELTA CHIAVE (criticità C4): SCHEMA PIATTO. I modelli piccoli come llama3.2 falliscono sui campi condizionali: 
la diagnostica mostra che lasciano i sottocampi a null. Usiamo quindi un unico campo 'oggetto'
enumerato (mattina/pomeriggio/notte/festivi/lunedi..domenica): 
un solo campo da riempire, niente logica condizionale. La complessita' (dedurre il tipo dall'oggetto) la sposta il NOSTRO codice deterministico, non l'LLM debole.

Criticità: C1 (LLM solo NL->dati), C2 (structured output + validazione + fallback), C4 (intensita' 1-5; schema semplificato per il modello piccolo).

"""

from typing import List, Literal
from pydantic import BaseModel, Field

from preferences import (
    Preferenza, Lavoratore,
    PREF_TURNO, PREF_FESTIVO, PREF_GIORNO_OFF,
    DESIDERA, EVITA, MATTINA, POMERIGGIO, NOTTE,
)



# 1) SCHEMA PYDANTIC PIATTO - un solo campo 'oggetto', niente condizionali
class PreferenzaLLM(BaseModel):
    """Una preferenza, in forma piatta (facile per modelli piccoli)."""
    oggetto: Literal[
        "mattina", "pomeriggio", "notte", "festivi",
        "lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"
    ] = Field(description="A cosa si riferisce la preferenza: un turno "
                          "(mattina/pomeriggio/notte), i giorni festivi, oppure "
                          "un giorno della settimana che vuole libero")
    intensita: int = Field(description="Da 1 a 5: 1=leggerissima, 2=quando possibile, 3=preferisco, 4=tengo molto, 5=assolutamente")
    direzione: Literal["desidera", "evita"] = Field(description="desidera se lo vuole, evita se non lo vuole")


class PreferenzeLLM(BaseModel):
    """Tutte le preferenze di una frase. Lista VUOTA se non ce ne sono."""
    preferenze: List[PreferenzaLLM]


# 2) CONVERSIONE
_TURNI = {"mattina": MATTINA, "pomeriggio": POMERIGGIO, "notte": NOTTE}
_GIORNI = {"lunedi": 0, "martedi": 1, "mercoledi": 2, "giovedi": 3, "venerdi": 4, "sabato": 5, "domenica": 6}


def _converti(p_llm):
    direzione = DESIDERA if p_llm.direzione == "desidera" else EVITA
    intensita = max(1, min(5, p_llm.intensita))
    obj = p_llm.oggetto
    if obj in _TURNI:
        return Preferenza(PREF_TURNO, intensita, direzione, turno=_TURNI[obj])
    if obj == "festivi":
        return Preferenza(PREF_FESTIVO, intensita, direzione)
    if obj in _GIORNI:
        # giorno_off è sempre "desidera il giorno libero"
        return Preferenza(PREF_GIORNO_OFF, intensita, DESIDERA,
                          giorno_settimana=_GIORNI[obj])
    return None



# 3) BACKEND OLLAMA
def _costruisci_chain(model="llama3.2"):
    from langchain_ollama import ChatOllama
    from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
    from langchain_core.utils.function_calling import tool_example_to_messages

    prompt_template = ChatPromptTemplate.from_messages([
        ("system",
         "Sei un estrattore di preferenze per turni ospedalieri. Per ogni "
         "preferenza presente nella frase indica: oggetto (mattina, pomeriggio, "
         "notte, festivi, o un giorno della settimana), intensita' 1-5, direzione "
         "(desidera/evita). Estrai TUTTE le preferenze presenti. Se non ce ne "
         "sono, restituisci lista vuota. Non inventare."),
        MessagesPlaceholder("examples"),
        ("human", "{text}"),
    ])

    example_pairs = [
        ("Preferisco i turni mattutini ed evito le notti quando possibile.",
         PreferenzeLLM(preferenze=[
             PreferenzaLLM(oggetto="mattina", intensita=3, direzione="desidera"),
             PreferenzaLLM(oggetto="notte", intensita=2, direzione="evita"),
         ])),
        ("Non voglio assolutamente lavorare nei giorni festivi.",
         PreferenzeLLM(preferenze=[
             PreferenzaLLM(oggetto="festivi", intensita=5, direzione="evita"),
         ])),
        ("Mi adatto a tutto, nessuna preferenza particolare.",
         PreferenzeLLM(preferenze=[])),
        ("Vorrei il martedì libero e preferisco il pomeriggio.",
         PreferenzeLLM(preferenze=[
             PreferenzaLLM(oggetto="martedi", intensita=2, direzione="desidera"),
             PreferenzaLLM(oggetto="pomeriggio", intensita=3, direzione="desidera"),
         ])),
        ("Faccio volentieri le notti ma non sopporto i festivi.",
         PreferenzeLLM(preferenze=[
             PreferenzaLLM(oggetto="notte", intensita=3, direzione="desidera"),
             PreferenzaLLM(oggetto="festivi", intensita=4, direzione="evita"),
         ])),
    ]
    example_messages = []
    for txt, data_obj in example_pairs:
        example_messages.extend(
            tool_example_to_messages(txt, [data_obj],
                                     ai_response="Ecco le preferenze estratte.")
        )
    prompt_template = prompt_template.partial(examples=example_messages)

    llm = ChatOllama(model=model, temperature=0.0, num_predict=512
                     ).with_structured_output(schema=PreferenzeLLM)
    return prompt_template, llm


def estrai_con_ollama(testo, model="llama3.2"):
    prompt_template, llm = _costruisci_chain(model)
    formatted = prompt_template.invoke({"text": testo})
    risultato = llm.invoke(formatted)
    return [c for c in (_converti(p) for p in risultato.preferenze) if c]



# 4) BACKEND FINTO-LLM 
def estrai_con_finto(testo):
    t = testo.lower()
    prefs = []

    def intensita():
        if any(w in t for w in ["assolutamente", "mai", "deve", "sopporto"]):
            return 5
        if any(w in t for w in ["molto", "tengo", "voglio"]):
            return 4
        if any(w in t for w in ["quando possibile", "piacerebbe", "vorrei", "volentieri"]):
            return 2
        if any(w in t for w in ["preferisc", "preferir"]):
            return 3
        return 3

    radici = {"matt": MATTINA, "pomerigg": POMERIGGIO, "nott": NOTTE}
    for radice, codice in radici.items():
        if radice in t:
            evita = any(w in t for w in ["evit", "non ", "no "])
            prefs.append(Preferenza(PREF_TURNO, intensita(),
                                    EVITA if (evita and radice == "nott") else DESIDERA,
                                    turno=codice))
    if "festiv" in t:
        prefs.append(Preferenza(PREF_FESTIVO, intensita(), EVITA))
    for nome, idx in _GIORNI.items():
        if nome in t and any(w in t for w in ["liber", "off", "riposo"]):
            prefs.append(Preferenza(PREF_GIORNO_OFF, intensita(), DESIDERA,
                                    giorno_settimana=idx))
            break
    return prefs


# 5) INTERFACCIA UNIFICATA
def estrai_preferenze(testo, backend="ollama"):
    if backend == "ollama":
        try:
            prefs = estrai_con_ollama(testo)
        except Exception as e:
            print(f"  [fallback finto-LLM: {type(e).__name__}]")
            return _sanita(estrai_con_finto(testo))
        return _sanita(prefs)
    return _sanita(estrai_con_finto(testo))


def _sanita(prefs, max_per_tipo=2):
    """
    Rete di sicurezza (criticita' C2): difende il sistema dalle allucinazioni
    dell'LLM. Un modello piccolo puo' inventare preferenze incoerenti (es. 6
    giorni_off diversi da 'non voglio i festivi'). Qui:
      - limitiamo il numero di preferenze dello stesso tipo (oltre `max_per_tipo`
        e' quasi certamente un'allucinazione)
      - rimuoviamo duplicati esatti
    Le preferenze scartate vengono segnalate, non passate silenziosamente al solver.
    """
    from preferences import PREF_GIORNO_OFF
    viste = []
    per_tipo = {}
    scartate = 0
    for p in prefs:
        chiave = (p.tipo, getattr(p, "turno", None),
                  getattr(p, "giorno_settimana", None), p.direzione)
        if chiave in [(_p.tipo, getattr(_p, "turno", None),
                       getattr(_p, "giorno_settimana", None), _p.direzione)
                      for _p in viste]:
            scartate += 1
            continue  # duplicato esatto
        per_tipo.setdefault(p.tipo, 0)
        if per_tipo[p.tipo] >= max_per_tipo:
            scartate += 1
            continue  # troppe dello stesso tipo: probabile allucinazione
        per_tipo[p.tipo] += 1
        viste.append(p)
    if scartate:
        print(f"   [sanita] scartate {scartate} preferenze sospette (allucinazione LLM)")
    return viste


def costruisci_lavoratore(worker_id, nome, frase_nl, backend="ollama"):
    return Lavoratore(id=worker_id, nome=nome,
                      preferenze=estrai_preferenze(frase_nl, backend=backend))


if __name__ == "__main__":
    import sys
    backend = sys.argv[1] if len(sys.argv) > 1 else "ollama"
    print("=" * 64)
    print(f"FASE 1 - Estrazione preferenze (backend: {backend})")
    print("=" * 64)
    frasi = [
        (0, "X", "Faccio volentieri le notti ma non sopporto i festivi."),
        (1, "Y", "Mi piacerebbe avere il venerdì libero."),
        (2, "Z", "Nessun problema con qualsiasi turno."),
        (3, "W", "Preferisco evitare il pomeriggio e tengo molto alle mattine."),
    ]
    for wid, nome, frase in frasi:
        lav = costruisci_lavoratore(wid, nome, frase, backend=backend)
        print(f"\n{nome}: \"{frase}\"")
        if not lav.preferenze:
            print("   -> nessuna preferenza estratta")
        for p in lav.preferenze:
            extra = ""
            if p.tipo == PREF_TURNO:
                extra = f", turno={p.turno}"
            elif p.tipo == PREF_GIORNO_OFF:
                extra = f", giorno_sett={p.giorno_settimana}"
            print(f"   -> tipo={p.tipo}, intensita={p.intensita}, "
                  f"dir={'+' if p.direzione>0 else '-'}{extra}")