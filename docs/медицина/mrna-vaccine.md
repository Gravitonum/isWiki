# mRNA-вакцина (синтетическая мРНК в липидных наночастицах)

<span class="badge badge-ru">Медицина</span> <span class="badge badge-sредne">2020</span> <span class="badge badge-problem">сверхчистое оборудование</span>

## Задача

Создать вакцину, которая содержит не сам antigen или ослабленный virus, а instructions — synthetic messenger RNA molecule encoding viral antigen protein. Once injected into muscle cells, the cell's own machinery reads this mRNA and produces antigen protein → immune system sees it as foreign → generates antibodies + T-cell response → immunological memory.

Это радикально другой подход: вместо injecting killed/attenuated pathogen (как у Дженнера или Пастера), мы inject genetic code и заставляем тело производить antigen self-generated. Faster development, easier production scalability, ability to rapidly swap target antigens by changing just the encoded sequence.

## Стартовая точка

Мир знает: молекулярная биология существует (DNA double helix discovered 1953, genetic code cracked 1960s), recombinant DNA technology (1970s), polymerase chain reaction PCR (1985). Lipid nanoparticles for drug delivery developed 2000s–2010s. Nucleoside modification (pseudouridine in mRNA) reduces innate immune rejection of synthetic mRNA.

But mRNA vaccines require:
- Molecular biology lab with biosafety level equipment.
- Enzyme synthesis machine (T7 RNA polymerase transcription kit, ~).
- Ultra-pure reagents (nuclease-free water, high-fidelity enzymes).
- Lipid nanoparticle formulation capability (microfluidic mixing device, ultra-pure lipids).
- Cold chain storage at -20 °C to -70 °C.

None of this is available outside advanced industrialized countries post-2000.

Ресурсы: synthetic nucleotides (ATP, UTP, GTP, CTP modified with pseudouridine), lipid molecules (ionizable amino-lipid, cholesterol, phospholipid, PEG-lipid), buffer salts, nuclease-free water. Все требуют petrochemical + biochemical infrastructure.

## Как делали исторически

Modern mRNA vaccine development timeline:
- **1990:** first successful gene therapy using mRNA injection (Jae et al.). Proved concept: mRNA delivered into cells → translated into protein. But unstable, degraded quickly, caused innate immune response.
- **2005:** Karikó and Weissman published key paper showing that nucleoside-modified mRNA (replacing uridine with pseudouridine) dramatically reduces innate immune activation while maintaining translation efficiency.
- **2012–2018:** lipid nanoparticle (LNP) delivery refined. Ionizable amino-lipids (like DLin-MC3-DMA, ALC-0330) allow efficient cellular uptake and endosomal escape.
- **2020:** BioNTech/Pfizer (BNT162b2) and Moderna (mRNA-1273) developed SARS-CoV-2 vaccines within weeks of genome sequencing, due to pre-existing platform.

Production process for Pfizer/BioNTech BNT162b2:
1. Clone Sars-CoV-2 spike gene (optimized codons, stabilizing mutations) into circular DNA template (plasmid).
2. Linearize plasmid by restriction enzyme digestion.
3. Transcribe linear DNA into mRNA using T7 RNA polymerase →產物 capped mRNA with pseudouridine modification.
4. Purify mRNA (remove unincorporated nucleotides, enzymes, contaminants) via chromatography.
5. Formulate into lipid nanoparticles: mix purified mRNA with lipid mixture (ionizable lipid + DSPC + cholesterol + PEG-lipid) using microfluidic chip (rapid aqueous-to-organic phase mixing → spontaneous LNP formation).
6. Dilute, filter (0.22 µm sterilizing filter), fill into vials.
7. Store at -70 °C (ultra-cold freezer required).

## Пошагово

1. **Design the antigen sequence.** Identify target virus (SARS-CoV-2 spike protein). Optimize codon usage for human cells. Add stabilizing mutations (e.g., proline substitution to lock prefusion conformation). Design full-length open reading frame (ORF). *Риск：** если последовательность wrong or contains cryptic splice sites → cell makes wrong protein or nothing useful.

2. **Synthesize DNA template.** PCR-amplify optimized ORF, clone into plasmid vector containing T7 promoter upstream and downstream poly-A tail sequence. Transform into bacteria (E. coli DH5α), grow overnight in LB medium with antibiotic selection. Extract plasmid DNA using alkaline lysis protocol. *Риск:** bacterial contamination of plasmid prep → degraded mRNA after transcription. Quality control via agarose gel electrophoresis и spectrophotometry (A260/A280 > 1.8).

3. **Linearize the plasmid.** Digest circular plasmid with specific restriction enzyme → produce linear template for transcription. Run on gel to verify correct size. Purify fragments. *Риск:** incomplete digestion → circular templates transcribe continuously, producing abnormally long RNA products.

4. **Transcribe mRNA in vitro.** Mix linearized DNA template with NTP mix (containing modified N1-methyl-pseudouridine instead of standard UTP), T7 RNA polymerase, cap analog (ARCA), buffer. Incubate at 37°C for 2 hours. Treat with DNase to remove template DNA. *Риск:** incomplete capping → uncapped mRNA recognized by cellular sensors → rapid degradation + strong innate immune response (fever, cytokine storm risk).

5. **Purify mRNA.** Use silica-column binding (RNA binds to column in high salt, wash away proteins/enzymes/NTPs, elute in low salt/nuclease-free water). Check purity by capillary electrophoresis (Agilent TapeStation): should show single sharp peak at expected molecular weight, no smearing (degradation) or small peaks (short fragments). *Риск：** residual RNase from environment degrades mRNA during purification. Nuclease-free environment critical.

6. **Formulate into lipid nanoparticles.** Mix purified mRNA solution with aqueous ethanol buffer containing ionizable lipid (ALC-0315/DLN-KDLL), DSPC, cholesterol, PEG-2000-DMG. Rapidly inject aqueous RNA stream into organic lipid stream using microfluidic mixer (T-junction or staggered herringbone pattern). Within seconds, lipids self-assemble around mRNA →形成 LNP of ~80–100 nm diameter. Dilute with PBS, filter sterilize. *Риск：** particle size distribution affects biodistribution — too big (>150nm) gets trapped in lung; too small (<50nm) may not protect RNA from degradation. Need precise flow rate control.

7. **Quality control tests.** Particle size by dynamic light scattering (DLS). Encapsulation efficiency by RiboGreen fluorescence assay. Potency by in vitro translation followed by ELISA for produced antigen. Endotoxin testing (LAL assay). Sterility test (bacterial/fungal culture growth). *Риск：** QC requires sophisticated instruments unavailable outside research labs. No cheap alternatives exist.

8. **Fill and freeze.** Dispense into glass vials, stopper, seal under nitrogen atmosphere (prevent oxidation of ionizable lipid). Store at -70 °C until distribution. *Риск:** once thawed and used, vaccine must be used within 5–12 hours (depends on dilution). Cannot be refrozen. Supply chain cold chain breaks → waste.

## Чего не хватает

- **Молекулярной биологии инфраструктуры** — без термал циклеров, электрофорез аппаратов, спектрофотометров, центрифуг нельзя синтезировать nor purify mRNA. Весь процесс требует university-level molecular biology lab.
- **Высокоочищенных реагентов** — нуклеазно-чистая вода, high-fidelity ферменты, synthetic nucleotides с модификациями (N1-methylpseudouridine). Эти материалы производятся только несколькими компаниями worldwide (Thermo Fisher, Merck, Biognost).
- **Microfluidics для LNP formulation** — precise mixing at microliter-per-second flow rates required for consistent particle size. Hand-made alternative (syringe pump + T-connector) possible but yields variable results. Batch-to-batch consistency suffers.
- **Сверххолодного хранения (-70°C)** — стандартные холодильники (-20°C) insufficient for long-term stability. Dry ice (-78.5°C) usable for transport but logistics expensive. См. общую проблему [холодовой цепи](../проблемы/критические-узкие-места.md).

## Узкие места и риски

| Где | Почему провалится |
|---|---|
| Деградация РНК | mRNA extremely susceptible to RNase degradation. Ambient environment contaminated with RNases from skin, dust, bacteria. Must work in RNase-free hood with gloves, dedicated pipettes, certified reagents. |
| Неоптимальное кодирование | Если использовать natural (не оптимизированный для человека) codon sequence → slower translation → less protein produced → weaker immune response. Codon optimization algorithm known only post-genomic era. |
| Воспалительная реакция | Even with pseudouridine modification, some patients experience fever, fatigue, headache post-injection. In rare cases (~1 per million for Pfizer) anaphylaxis occurs. Usually due to PEG component, not mRNA itself. |
| Логистика холода | Requires -70°C ultra-low freezer for storage, -20°C for short-term. Transport in dry ice. Many regions lack infrastructure → vaccine arrives warm → useless. WHO estimates ~30% vaccine wasted due to cold-chain failures in developing countries. |
| Стоимость производства | Per-dose cost ~–15 for materials + manufacturing overhead. Much higher than traditional killed-virus vaccines (–2/dose). Infrastructure investment (bioreactors, QC labs, cold chain) multiplies total cost. |

## Результат и характеристики

Получаем: highly effective vaccine (~95 % against symptomatic SARS-CoV-2 infection initially, ~80 % against severe disease even with variants), fast development cycle (genome sequenced Jan 2020 → clinical trials May 2020 → approved Dec 2020).

Parameters:
- **Эффективность:** ~95 % prevention of symptomatic infection (original strain); wanes to ~70–80 % against Omicron without booster.
- **Разработка время:** months instead of years compared to conventional vaccines. Platform reusable for any pathogen once infrastructure established.
- **Безопасность:** no live virus involved → zero risk of vaccine-derived infection. Side effects generally mild (injection site pain, fatigue, headache lasting 1–3 days). Rare serious events: anaphylaxis (~5–10 per million doses), myocarditis (mainly young males, ~10–50 per million doses for mRNA-1273).
- **Хранение:** frozen -70 °C shelf life 6 months; thawed -20 °C stability 5 days; diluted at 2–8 °C use within 5–12 hours.
- **Доза:** 30 µg (Pfizer) or 100 µg (Moderna) per 0.3 mL injection dose. Two shots spaced 3–4 weeks apart; booster every 6 months.

Проверка: Phase III clinical trial with 30,000+ participants randomized to vaccine vs placebo. After second dose, monitor for symptomatic SARS-CoV-2 infection over 2 months. If vaccine group has ≤5% incidence while placebo group ≥50% → efficacy ≥90 %. Confirmed: both Pfizer and Moderna achieved ~95 % primary efficacy.

## Ссылки

- [Вакцинация](вакцинация.md) — historical predecessor, same goal completely different mechanism
- [Пенициллин](пенициллин.md) — both represent biopharmaceutical breakthroughs at vastly different technological levels
- [Критические узкие места](../проблемы/критические-узкие-места.md)

## См. также

- [Обзор медицины](index.md)
- [Барометр](../наука/барометр.md) — от эмпирических методов к точным количественным измерениям
