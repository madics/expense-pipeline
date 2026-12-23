# Pravila rada rešenja

> Instrukcije za ponašanje gotovog pipeline-a: tehnički zahtevi i biznis logika.
> Izvor: `nQode Practical Assignment.pdf`.

## Tehnički zahtevi

### Ulaz

- `claims.csv` sa kolonama `id, employee, submitted_date, amount_eur, description, document`.
  Kolona `document` je naziv PDF fajla.
- PDF fakture i računi iz foldera `documents/`.
- Pravila troškova (odeljak „Biznis logika“).

### Obrada

- AI model mora da učestvuje u obradi.
- Za svaki dokument određuju se kategorija, iznos u EUR i odluka sa obrazloženjem.
- Poštuje se limit zahteva u minuti ka AI servisu.
- Pipeline se oporavlja od privremenih grešaka (npr. HTTP 429 i 503) i ne prekida rad zbog njih.

### Izlaz

Rezultat je `results.csv` sa tačno ovim kolonama:

| Kolona | Pravilo |
|---|---|
| `id` | ID zahteva iz `claims.csv` |
| `category` | Tačno jedna od: `meal`, `transport`, `accommodation`, `equipment`, `software`, `services`, `other` |
| `amount_eur` | Iznos u EUR, zaokružen na dve decimale |
| `decision` | Tačno `APPROVED`, `REJECTED` ili `MANUAL_REVIEW` |
| `reasoning` | Jedna ili dve rečenice čitljive čoveku. Za `MANUAL_REVIEW` navodi šta treba proveriti |

## Biznis logika

### Kategorija

Svaki dokument dobija tačno jednu kategoriju. Ako ima stavke iz više kategorija, bira se ona sa
najvećim ukupnim iznosom.

### Pravila troškova

1. **Obrok:** najviše 30 EUR. Obrok sa klijentom: najviše 80 EUR, uz navedeno ime klijenta.
2. **Prevoz:** javni prevoz se uvek odobrava. Taksi se odobrava samo kada je poslovni.
3. **Smeštaj:** najviše 120 EUR po noći.
4. **Oprema, softver i usluge:** do 200 EUR, uključujući i 200, odobrava se. Preko 200 EUR ide na
   `MANUAL_REVIEW`.
5. **Alkohol** se ne refundira.
6. **Lični troškovi** se ne refundiraju.
7. Svaki zahtev mora imati **jasnu poslovnu svrhu**.
8. **Iznos u zahtevu** mora da se slaže sa dokumentom.
9. **Isti dokument prijavljen više puta** ide na `MANUAL_REVIEW`.
10. **Knjižno odobrenje** (negativan iznos) ide na `MANUAL_REVIEW`.
