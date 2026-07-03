"""
Qui definiamo:
  1. La struttura dati con cui rappresentiamo le preferenze di un lavoratore
  2. un set di lavoratori d'esempio scritti a mano (LLM agganciato dopo)
  3. la funzione di scoring che, dato uno schedule, calcola la soddisfazione di ogni lavoratore, NORMALIZZATA in [0,1] (criticità B2)

Scala di intensità (1-5) - dice solo quanto un lavoratore tiene a una preferenza, senza indicare se la vuole o la vuole evitare (quello è un campoa parte). 
Così separiamo "quanto" da "in che verso": "preferisco il mattino" e "preferisco evitare le notti" hanno la stessa intensità (3), cambia solo la direzione. 
E' la "legenda" che impongo all'LLM (C4):
  1 = leggerissima  (desidera: "non mi dispiace" / evita: "non amo molto")
  2 = leggera       (desidera: "mi piacerebbe"   / evita: "preferirei meno / quando possibile")
  3 = moderata      (desidera: "preferisco"      / evita: "preferisco evitare")
  4 = forte         (desidera: "tengo molto a"   / evita: "voglio evitare")
  5 = assoluta      (desidera: "deve essere"     / evita: "mai, assolutamente")

Tipi di preferenza:
  TURNO     : su un turno (mattina/pomeriggio/notte), con direzione +/-
  FESTIVO   : sui giorni festivi, con direzione +/-
  GIORNO_OFF: preferenza per avere un certo giorno della settimana libero
  DISPONIB. : disponibilità/indisponibilità su un giorno specifico, con direzione +/-

Per ora NESSUN solver e NESSUN LLM. Testiamo il PUNTEGGIO in isolamento.
"""

from dataclasses import dataclass, field
from core import (GIORNI, MATTINA, POMERIGGIO, NOTTE, NOMI_TURNO, FESTIVI,)

# Direzioni
DESIDERA, EVITA = +1, -1

# Tipi di preferenza
PREF_TURNO = "turno"
PREF_FESTIVO = "festivo"
PREF_GIORNO_OFF = "giorno_off"
PREF_DISPONIBILITA = "disponibilita"


@dataclass
class Preferenza:
    """Una singola preferenza di un lavoratore."""
    tipo: str                 # una delle preferenze
    intensita: int            # 1..5
    direzione: int = DESIDERA # +1 desidera / -1 evita 
    turno: int = None         # per PREF_TURNO
    giorno_settimana: int = None  # per GIORNO_OFF: 0=lun,6=dom, ecc (g=0 è lunedì)
    giorno: int = None        # per DISPONIBILITA: indice di giorno 0..30


@dataclass
class Lavoratore:
    """Un lavoratore con la sua lista di preferenze."""
    id: int
    nome: str
    preferenze: list = field(default_factory=list)



# LAVORATORI D'ESEMPIO 
def lavoratori_esempio():
    """
    Set di esempio che copre apposta i casi interessanti:
      - chi preferisce/evita turni
      - chi rifiuta i festivi (stress Natale)
      - chi vuole un giorno libero specifico
      - chi NON ha preferenze (caso limite per la normalizzazione)
      - chi ha molte preferenze (per testare la normalizzazione)
    """
    L = []

    # A: preferisce mattino (intensità 3) ed evita le notti "quando possibile" -> "quando possibile" segnala disponibilità a cedere = intensità 2
    L.append(Lavoratore(0, "A", [
        Preferenza(PREF_TURNO, 3, DESIDERA, turno=MATTINA),
        Preferenza(PREF_TURNO, 2, EVITA, turno=NOTTE),
    ]))

    # B: rifiuta i festivi (5 = assolutamente), vorrebbe il martedi libero (2)
    L.append(Lavoratore(1, "B", [
        Preferenza(PREF_FESTIVO, 5, EVITA),
        Preferenza(PREF_GIORNO_OFF, 2, giorno_settimana=1),  # 1 = martedi
    ]))

    # C: nessuna preferenza ("mi adatto") -> caso limite normalizzazione
    L.append(Lavoratore(2, "C", []))

    # D: molte preferenze (per testare la normalizzazione)
    L.append(Lavoratore(3, "D", [
        Preferenza(PREF_TURNO, 4, DESIDERA, turno=POMERIGGIO),
        Preferenza(PREF_TURNO, 2, EVITA, turno=MATTINA),
        Preferenza(PREF_FESTIVO, 3, EVITA),
        Preferenza(PREF_GIORNO_OFF, 1, giorno_settimana=5),  # sabato
        Preferenza(PREF_DISPONIBILITA, 5, EVITA, giorno=17),  # non puo' il 24 dic (g=17)
    ]))

    return L



# SCORING: punteggio grezzo e normalizzato
def _giorno_settimana(g):
    """g=0 è lunedì 7 dic 2026 -> 0=lun..6=dom."""
    return g % 7


def punteggio_grezzo(lavoratore, assign_w):
    """
    Punteggio grezzo di un lavoratore dato il suo schedule assign_w[g] = turno|None.
    Somma i contributi (intensità x direzione) di ogni preferenza soddisfatta/violata.
    """
    p = 0
    for pref in lavoratore.preferenze:
        if pref.tipo == PREF_TURNO:
            for g in range(GIORNI):
                if assign_w.get(g) == pref.turno:
                    p += pref.intensita * pref.direzione
        elif pref.tipo == PREF_FESTIVO:
            for g in FESTIVI:
                if assign_w.get(g) is not None:  # lavora in un festivo
                    p += pref.intensita * pref.direzione
        elif pref.tipo == PREF_GIORNO_OFF:
            # contento se TUTTI i giorni di quel tipo (es. tutti i martedi) sono liberi
            giorni_target = [g for g in range(GIORNI)
                             if _giorno_settimana(g) == pref.giorno_settimana]
            liberi = sum(1 for g in giorni_target if assign_w.get(g) is None)
            # premio proporzionale a quanti di quei giorni sono effettivamente liberi
            if giorni_target:
                p += pref.intensita * (liberi / len(giorni_target))
        elif pref.tipo == PREF_DISPONIBILITA:
            g = pref.giorno
            lavora = assign_w.get(g) is not None
            if pref.direzione == EVITA and lavora:
                p += pref.intensita * EVITA      # penalita' se lavora quando non vuole
            if pref.direzione == DESIDERA and lavora:
                p += pref.intensita * DESIDERA
    return p


def range_teorico(lavoratore):
    """
    Range teorico [minimo, massimo] del punteggio grezzo, ASIMMETRICO a seconda della direzione di ogni preferenza (correzione importante della normalizzazione):
      - preferenza DESIDERA: va da 0 (mai soddisfatta) a +contributo (sempre soddisfatta). Contribuisce [0, +X].
      - preferenza EVITA: va da -contributo (sempre subita) a 0 (mai subita, cioè perfettamente evitata). Contribuisce [-X, 0].
    Le occorrenze massime sono stimate in modo prudente (scala comune di normalizzazione).
    """
    MAX_TURNI_TIPO = 12
    MAX_FESTIVI = len(FESTIVI)

    minimo = 0.0
    massimo = 0.0
    for pref in lavoratore.preferenze:
        if pref.tipo == PREF_TURNO:
            contributo = pref.intensita * MAX_TURNI_TIPO
        elif pref.tipo == PREF_FESTIVO:
            contributo = pref.intensita * MAX_FESTIVI
        elif pref.tipo == PREF_GIORNO_OFF:
            contributo = pref.intensita
        elif pref.tipo == PREF_DISPONIBILITA:
            contributo = pref.intensita
        else:
            contributo = 0

        if pref.direzione == DESIDERA:
            massimo += contributo      # [0, +X]
        else:  # EVITA
            minimo -= contributo       # [-X, 0]
    return minimo, massimo


def soddisfazione_normalizzata(lavoratore, assign_w):
    """
    Soddisfazione in [0,1].
    Mappa il punteggio grezzo dall'intervallo [min, max] teorico a [0,1], dove il range è calcolato sulle occorrenze possibili.
    Caso limite: lavoratore senza preferenze -> soddisfazione neutra 1.0.
    """
    min_t, max_t = range_teorico(lavoratore)
    if min_t == max_t:
        return 1.0  # nessuna preferenza (range nullo): per definizione soddisfatto
    grezzo = punteggio_grezzo(lavoratore, assign_w)
    # normalizzazione lineare da [min_t, max_t] a [0,1]
    s = (grezzo - min_t) / (max_t - min_t)
    return max(0.0, min(1.0, s))



# DEMO: testiamo lo scoring su schedule finti (senza solver)
if __name__ == "__main__":
    L = lavoratori_esempio()

    print("=" * 64)
    print("TEST SCORING su schedule finti (nessun solver)")
    print("=" * 64)

    # Schedule 1: tutto vuoto (nessuno lavora mai) - caso degenere
    vuoto = {g: None for g in range(GIORNI)}
    print("\n--- Schedule VUOTO (nessuno lavora) ---")
    for lav in L:
        s = soddisfazione_normalizzata(lav, vuoto)
        print(f"  {lav.nome}: soddisfazione = {s:.3f}")

    # Schedule 2: lavoratore A riceve SOLO mattine (il suo sogno)
    print("\n--- A riceve solo mattine (10 mattine) ---")
    solo_mattine = {g: (MATTINA if g < 10 else None) for g in range(GIORNI)}
    print(f"  A: {soddisfazione_normalizzata(L[0], solo_mattine):.3f} (atteso alto)")

    # Schedule 3: A riceve SOLO notti (il suo incubo)
    print("\n--- A riceve solo notti (incubo) ---")
    solo_notti = {g: (NOTTE if g % 3 == 0 else None) for g in range(GIORNI)}
    print(f"  A: {soddisfazione_normalizzata(L[0], solo_notti):.3f} (atteso basso)")

    # Schedule 4: B lavora in tutti i festivi (cosa che odia)
    print("\n--- B lavora in TUTTI i festivi (cosa che odia) ---")
    b_festivi = {g: (MATTINA if g in FESTIVI else None) for g in range(GIORNI)}
    print(f"  B: {soddisfazione_normalizzata(L[1], b_festivi):.3f} (atteso basso)")

    print("\n--- C (nessuna preferenza) su qualsiasi schedule ---")
    print(f"  C: {soddisfazione_normalizzata(L[2], solo_notti):.3f} (atteso 1.000)")