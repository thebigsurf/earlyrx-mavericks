# Offline voice benchmark

What this measures: the keyless path. A spoken order, as the browser's speech recogniser writes it, goes through the offline rules reader and the pharmacy checks. No Gemini key, no network.

- Orders read fully right: **25 of 26** (96%)
- Order lines right (item, count, and clear-or-ask): **37 of 38** (97%)
- Lines that must be asked back, not shown as settled: 8
- Average time per order: 104 ms on a laptop

These numbers are from the 1 Dec build. This build is measured by `cd backend && python -m tests.eval_offline` (and `--noise`).

## How it is scored

Each order has expected lines: the medicine, the count, and whether EarlyRx should show it as clear or ask the chemist. A line counts only when all three are right. "Ask" is the right answer for an unclear brand ("Crocin" could be three medicines), a part count ("dedh dabba" is 1.5 boxes, only whole packs go), a strength that is not on sale, or a syrup ordered as strips. An order counts when every line is right, no extra line appears, and the read-back language is right.

## Honest limits

- The orders were written by our team to sound like counter speech. They are not recordings of real chemists, and the expected answers are ours. Real speech will be messier.
- This tests the text after speech recognition. Recognition errors (a brand heard as a different word) are not measured here; they show up as unclear lines that EarlyRx asks about.
- The catalogue has 160 items. A brand outside it is never guessed; it stays a red line for the clerk.
- With a Gemini key, the model reads the order and these rules read it again as a second reader. Where the two disagree on an item or a count, the line is asked. That path is not scored here.
- A miss here is in the safe direction when EarlyRx asks about a line it could have shown as clear (for example a Marathi spelling of a brand it does not know well). A wrong item or count shown as clear is the miss that matters.

## Keyed path, checked by hand (30 Nov 2026)

Four of these orders were sent once through the Gemini path with a key, the rules running as second reader. The hero order came back with Dolo 650 and ORS clear and Crocin asked; the Marathi order read back in Marathi with both lines clear; "dedh dabba" was asked as a count; "Benadryl tablet" was asked. Model answers vary from run to run, so this is a spot check, not a score.

## Cases

| Said | Read back | Result |
| --- | --- | --- |
| Dolo 650 das patta, ORS paanch, Crocin ek box (hero order) | Aapka order: Dolo 650, das patte. ORS Sachet, paanch packet. Crocin: abhi pakka nahi. Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| bhaiya Dolo 650 das patta bhejo aur Electral bees packet | Aapka order: Dolo 650, das patte. Electral Powder, bees packet. Bhej doon? Haan ya nahi boliye. | right |
| Azithral 500 teen patta, Augmentin 625 do patta | Aapka order: Azithral 500, teen patte. Augmentin 625 Duo, do patte. Bhej doon? Haan ya nahi boliye. | right |
| Dolo 650 das patta nahi nahi bees patta (self-correction) | Aapka order: Dolo 650, bees patte. Bhej doon? Haan ya nahi boliye. | right |
| Calpol 500 pachaas patta aur Crocin mat bhejo (take-back) | Aapka order: Calpol 500, pachaas patte. Bhej doon? Haan ya nahi boliye. | right |
| Montair LC paanch patta, Levocet M das patta | Aapka order: Montair-LC, paanch patte. Levocet-M, das patte. Bhej doon? Haan ya nahi boliye. | right |
| um Dolo 650 umm ek darjan patta (darjan) | Aapka order: Dolo 650, baarah patte. Bhej doon? Haan ya nahi boliye. | right |
| ORS dhai darjan aur zinc bees patta (dhai darjan; count not strength) | Aapka order: ORS Sachet, tees packet. Zinc Dispersible Tablet, bees patte. Bhej doon? Haan ya nahi boliye. | right |
| Electral paune do darjan (paune do darjan) | Aapka order: Electral Powder, 21 packet. Bhej doon? Haan ya nahi boliye. | right |
| Dolo 650 dedh dabba (part count asked back) | Aapka order: Dolo 650, dedh dabba? Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| Azithral 500 saadhe teen patta (part count asked back) | Aapka order: Azithral 500, 3.5 patta? Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| Calpol 500 sava do patta (part count asked back) | Aapka order: Calpol 500, 2.25 patta? Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| Dolo saadhe chhe sau das patta (spoken strength) | Aapka order: Dolo 650, das patte. Bhej doon? Haan ya nahi boliye. | right |
| Benadryl tablet do patta (syrup ordered as strips) | Aapka order: Benadryl: abhi pakka nahi. Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| Dolo syrup ek bottle (which syrup strength) | Aapka order: Dolo: abhi pakka nahi. Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| डोलो 650 दस पत्ते, ओआरएस पांच पैकेट | Aapka order: Dolo 650, das patte. ORS Sachet, paanch packet. Bhej doon? Haan ya nahi boliye. | right |
| क्रोसिन एक बॉक्स (Devanagari unit, unclear brand) | Aapka order: Crocin: abhi pakka nahi. Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
| डोलो 650 दो पट्टी, बेनाड्रिल एक बोतल | Aapka order: Dolo 650, do patte. Benadryl Cough Formula, ek botal. Bhej doon? Haan ya nahi boliye. | right |
| ओआरएस डेढ़ दर्जन (dedh darjan) | Aapka order: ORS Sachet, athaarah packet. Bhej doon? Haan ya nahi boliye. | right |
| डोलो 650 दहा पट्ट्या, ORS पाच | तुमची ऑर्डर: Dolo 650, दहा पट्ट्या. ORS Sachet, पाच पाकिटे. पाठवू का? हो किंवा नाही सांगा. | right |
| अझिथ्रल 500 तीन पट्ट्या पाठवा (Marathi brand spelling) | तुमची ऑर्डर: Azithral: अजून नक्की नाही. एक ओळ अजून नक्की नाही, आधी ती बरोबर करू. | miss: expected Azithral 500 x3 clear, got Azithral 500 x3 ask |
| send 10 strips of Dolo 650 and 5 ORS | Your order: Dolo 650, ten strips. ORS Sachet, five sachets. Shall I send it? Say yes or no. | right |
| Calpol 500 twenty strips, Sporlac ten sachets | Your order: Calpol 500, twenty strips. Sporlac, ten sachets. Shall I send it? Say yes or no. | right |
| dolo six fifty ten strips | Your order: Dolo 650, ten strips. Shall I send it? Say yes or no. | right |
| Pan 40 fifteen strips and Ondem 4 two strips | Your order: Pan 40, fifteen strips. Ondem 4, two strips. Shall I send it? Say yes or no. | right |
| Dolo 1000 do patta (strength not on sale) | Aapka order: Dolo: abhi pakka nahi. Ek line abhi pakki nahi hai, pehle use theek karte hain. | right |
