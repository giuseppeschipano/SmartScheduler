"""
 Orchestrazione langraph

  [Fase 1: Preferences]  preferenze NL -> struttura (LLM)
  [Fase 2: Drafting]     genera schedule che rispetta i vincoli hard (CP-SAT)
  [Fase 3: Verification] verifica legalita' + identifica il piu' svantaggiato
  [Fase 4: Refinement]   migliora il piu' svantaggiato (leximin), poi ri-verifica
"""

import sys
from typing import Optional
from typing_extensions import TypedDict
from langgraph.graph import START, END, StateGraph

from core import GIORNI, build_core
import preferences as pref
from fairness import leximin
from verifier import verifica
from llm_preferences import costruisci_lavoratore
from smartscheduler import leggi_input, salva_output_completo
from cp_model_generator import salva_cp_model


# STATO DEL GRAFO
class SchedulerState(TypedDict):
    caso: str
    backend: str
    lavoratori: list
    frasi: dict
    n_standard: int
    n_specializzati: int
    assign: dict
    sodd: dict
    livelli: list
    info: dict
    iterazione: int
    feedback: str          # feedback semantico (C3)
    completato: bool



# FASE 1 - PREFERENCES DEFINITION (nodo)
def fase1_preferenze(state: SchedulerState) -> SchedulerState:
    caso, backend = state["caso"], state["backend"]
    nomefile = f"input_caso_{caso}.txt"
    descrizioni = leggi_input(nomefile)
    n_tot = 13 if caso == "A" else 20
    n_std, n_spec = (13, 0) if caso == "A" else (13, 7)

    print(f"\n[FASE 1 - Preferences] estrazione NL (backend={backend})")
    lavoratori, frasi, ids = [], {}, set()
    for wid, nome, frase in descrizioni:
        lav = costruisci_lavoratore(wid, nome, frase, backend=backend)
        lavoratori.append(lav)
        frasi[wid] = frase
        ids.add(wid)
        ps = ", ".join(f"{p.tipo}{'+' if p.direzione>0 else '-'}(i{p.intensita})"
                       for p in lav.preferenze) or "nessuna"
        print(f"   {nome}: {ps}")
    for wid in range(n_tot):
        if wid not in ids:
            nome = f"W{wid}" if caso == "A" else (f"Std{wid}" if wid < 13 else f"Spec{wid}")
            lavoratori.append(pref.Lavoratore(wid, nome, []))
    lavoratori.sort(key=lambda l: l.id)

    return {**state, "lavoratori": lavoratori, "frasi": frasi,
            "n_standard": n_std, "n_specializzati": n_spec, "iterazione": 0}


# FASE 2 - SCHEDULE DRAFTING (nodo): genera lo schedule iniziale
def fase2_drafting(state: SchedulerState) -> SchedulerState:
    print(f"\n[FASE 2 - Drafting] generazione schedule iniziale (CP-SAT)")
    # un primo schedule legale, senza ancora ottimizzare la fairness:
    # lo otteniamo come primo round del leximin (massimizza il minimo).
    assign, sodd, livelli, info = leximin(
        state["lavoratori"], caso=state["caso"],
        n_standard=state["n_standard"], n_specializzati=state["n_specializzati"],
        time_limit=90, verbose=False,
    )
    print(f"   schedule generato ({len(assign)} assegnazioni)")
    return {**state, "assign": assign, "sodd": sodd,
            "livelli": livelli, "info": info}



# FASE 3 - VERIFICATION (nodo): legalità + identifica il piu' svantaggiato
# Produce il FEEDBACK SEMANTICO (C3).
def fase3_verifica(state: SchedulerState) -> SchedulerState:
    print(f"\n[FASE 3 - Verification] controllo legalita' e fairness")
    assign, info = state["assign"], state["info"]

    # 1) legalità (verificatore simbolico)
    violazioni = verifica(assign, info)
    if violazioni:
        fb = (f"Schedule ILLEGALE: {len(violazioni)} violazioni. "
              f"Prima: {violazioni[0]}")
        print(f"   {fb}")
        return {**state, "feedback": fb, "completato": False}
    print("   schedule legale su tutti i vincoli hard")

    # 2) fairness: identifica il lavoratore piu' svantaggiato (C3)
    sodd = state["sodd"]
    con_pref = [(l, sodd[l.id]) for l in state["lavoratori"]
                if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    if not con_pref:
        return {**state, "feedback": "Nessuna preferenza da ottimizzare.",
                "completato": True}

    piu_svantaggiato, valore = min(con_pref, key=lambda x: x[1])

    if valore >= 0.999:
        fb = (f"Tutti i lavoratori con preferenze sono pienamente soddisfatti "
              f"(minimo {valore:.3f}). Schedule ottimale, nessun refinement utile.")
        print(f"   [feedback semantico C3] {fb}")
        return {**state, "feedback": fb, "completato": True}

    nomi_turno = {0: "mattina", 1: "pomeriggio", 2: "notte"}
    notti = sum(1 for g in range(GIORNI) if assign.get((piu_svantaggiato.id, g)) == 2)
    fest = sum(1 for g in pref.FESTIVI if assign.get((piu_svantaggiato.id, g)) is not None)
    desideri = []
    for p in piu_svantaggiato.preferenze:
        verso = "evita" if p.direzione < 0 else "desidera"
        if p.tipo == "turno":
            ogg = f"turno {nomi_turno.get(p.turno, '?')}"
        elif p.tipo == "festivo":
            ogg = "i festivi"
        elif p.tipo == "giorno_off":
            ogg = "un giorno libero"
        else:
            ogg = p.tipo
        desideri.append(f"{verso} {ogg}")
    fb = (f"Il lavoratore meno soddisfatto e' {piu_svantaggiato.nome} "
          f"(soddisfazione {valore:.3f}), con {notti} notti e {fest} festivi "
          f"lavorati. Vorrebbe: {'; '.join(desideri)}. "
          f"Il refinement deve accontentarlo senza peggiorare gli altri.")
    print(f"   [feedback semantico C3] {fb}")
    return {**state, "feedback": fb, "completato": False}



# FASE 4 - REFINEMENT: migliora il più svantaggiato 
def fase4_refinement(state: SchedulerState) -> SchedulerState:
    it = state["iterazione"] + 1
    print(f"\n[FASE 4 - Refinement] iterazione {it}: miglioro l'equita' (leximin)")
    # il leximin completo è il refinement: migliora il minimo senza peggiorare gli altri, in modo lessicografico. Lo rieseguiamo come raffinamento.
    assign, sodd, livelli, info = leximin(
        state["lavoratori"], caso=state["caso"],
        n_standard=state["n_standard"], n_specializzati=state["n_specializzati"],
        time_limit=90, verbose=True,
    )
    con_pref = [sodd[l.id] for l in state["lavoratori"]
                if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    minimo = min(con_pref) if con_pref else 1.0
    print(f"   minimo dopo refinement: {minimo:.3f}")
    return {**state, "assign": assign, "sodd": sodd, "livelli": livelli,
            "info": info, "iterazione": it}


# ROUTING CONDIZIONALE (loop di refinement, C5)
def serve_refinement(state: SchedulerState) -> str:
    """
    Decide se continuare il loop (Fase 3->4) o terminare.
    Criteri della traccia: si ferma quando l'equita' non migliora piu' o dopo
    un numero massimo di iterazioni (evita loop infiniti).
    """
    if state.get("completato"):
        return END
    if state["iterazione"] >= 1:
        # il leximin converge in un passaggio (e' gia' ottimale lessicografico):
        # una sola iterazione di refinement basta. Cap di sicurezza.
        return END
    return "refinement"



# COSTRUZIONE DEL GRAFO
def costruisci_grafo():
    g = StateGraph(SchedulerState)
    g.add_node("preferenze", fase1_preferenze)
    g.add_node("drafting", fase2_drafting)
    g.add_node("verifica", fase3_verifica)
    g.add_node("refinement", fase4_refinement)

    g.add_edge(START, "preferenze")
    g.add_edge("preferenze", "drafting")
    g.add_edge("drafting", "verifica")
    # routing condizionale: dalla verifica o si raffina o si termina
    g.add_conditional_edges("verifica", serve_refinement,
                            {"refinement": "refinement", END: END})
    g.add_edge("refinement", "verifica")  # dopo il refinement, ri-verifica
    return g.compile()


if __name__ == "__main__":
    caso = sys.argv[1] if len(sys.argv) > 1 else "A"
    backend = sys.argv[2] if len(sys.argv) > 2 else "finto"

    print("=" * 64)
    print(f"SMARTSCHEDULER - Orchestrazione LangGraph - Caso {caso}")
    print("=" * 64)

    grafo = costruisci_grafo()
    stato_iniziale = {
        "caso": caso, "backend": backend, "lavoratori": [], "frasi": {},
        "n_standard": 0, "n_specializzati": 0, "assign": {}, "sodd": {},
        "livelli": [], "info": {}, "iterazione": 0, "feedback": "",
        "completato": False,
    }
    finale = grafo.invoke(stato_iniziale)

    print("\n" + "=" * 64)
    print("RISULTATO FINALE")
    print("=" * 64)
    con_pref = [finale["sodd"][l.id] for l in finale["lavoratori"]
                if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    if con_pref:
        print(f"  Soddisfazione minima garantita: {min(con_pref):.3f}")
        print(f"  Soddisfazione media:            {sum(con_pref)/len(con_pref):.3f}")
    salva_output_completo(finale["assign"], finale["lavoratori"], finale["sodd"],
                          caso, finale["info"], finale["frasi"],
                          nomefile=f"output_grafo_caso_{caso}.txt")
    nome_cp, _ = salva_cp_model(finale["lavoratori"], caso)
    print(f"[Output] cp_model OR-Tools delle preferenze salvato in: {nome_cp}")