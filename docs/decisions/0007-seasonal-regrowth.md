# ADR 0007 — World ruleset v2 seasonal regrowth

- **Status** Implementation authorized by the owner on 2026-12-14. The numerical defaults below define the first research slice.
- **Purpose** Test whether seasonal changes in regeneration alter the food that agents encounter and how they move and eat. In SL-020, the global scarcity event activated and reduced regeneration in some runs, while each observed survival path matched its control. That study did not establish the cause of the null survival result. [SL-020 measured report](../../research/EVALUATION_V1.md#interpreting-the-scarcity-condition)

## Overview

The modeled entities and scales remain those of the grid, food patches, agents and market in [v1](0002-world-and-economy.md). World ruleset v2 adds a research-only control with constant regrowth and a seasonal treatment. Both use the existing seed streams, starting stocks and patch cap. Agent actions, observations, decision order and market terms use their current contracts. The existing app continues to load and run v1 experiments.

## Design concepts

Seasonality is an externally specified schedule. Agents experience its effects through food stocks in their current cell and cardinal neighbors. The model can reveal whether a policy changes its use of space when local food changes. The two-region design draws on seasonal resources in Sugarscape. The experiment evaluates fitness for this specific purpose using mechanism measures before survival. [Sugarscape](https://www.brookings.edu/books/growing-artificial-societies/) · [ODD protocol](https://jasss.soc.surrey.ac.uk/23/2/7.html)

## Details

- The west region is `x < floor(width / 2)`; the east includes the remaining columns. A season lasts 25 ticks. West starts growing and east starts lean. The roles switch at ticks 25, 50, 75, and every 25 ticks thereafter. The constant arm uses 1 food unit per patch per tick. Growing and lean rates are respectively 3/2 and 1/2 units, giving each patch the same nominal average over a complete two-season cycle before capacity effects.
- During the existing staged regeneration step, multiply the base rate by the active global and applicable local resource event factors. Cap the effective rate at four units. Add that exact amount to the patch’s fractional remainder and produce the integer part up to the ten-unit food capacity. Discard unused credit on saturation. Below capacity, retain only the fractional remainder across ticks, season changes and zero-rate events. Initialize remainders to zero. Only whole food units go into the stock and ledger. The staged remainder rolls back with the world if the tick fails.
- The v2 control uses the same fractional algorithm at a constant base rate. V1 keeps its whole-unit algorithm and original output formats. SL-028 introduced v2 as a headless research configuration. SL-029 persists the world ruleset and regrowth mode in the experiment JSON for baseline runs and adds optional decision-time evidence to v2 metrics. V1 configuration and metric records retain their prior fields. Q-learning checkpoints remain v1. Both versions use the existing Laboratory snapshot and Village contracts.
- The [prespecified protocol](../../research/SEASONAL_PROTOCOL_V2.md) defines the seed set, outcomes and verification. The first study leaves scheduled events empty to attribute observed differences to seasonality itself.
