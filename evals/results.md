# DealScout eval

Model: `gemini/gemini-3.5-flash-lite` · 8 golden buyers × 3 runs each

- Exact tier accuracy: **88%**
- Within one tier (never pursue vs skip): **100%**
- Buyers whose tier changed between runs: **12%**
- Average score spread between runs: **2.1 points**
- Failed calls: **0**

| Buyer | Expected | Got | Mean score | Spread | OK |
|---|---|---|---|---|---|
| Trimline Telematics | pursue | pursue | 95 | 0 | ✅ |
| Northwind Capital | pursue | pursue | 92 | 0 | ✅ |
| Gulf Mobility Group | maybe | maybe | 66 | 2 | ✅ |
| Atlas Retail Holdings | skip | skip | 18 | 10 | ✅ |
| OrbitPay | skip | skip | 0 | 0 | ✅ |
| Medina Ports Authority | skip | maybe | 38 | 5 | 〰️ |
| Shady Holdings | skip | skip | 0 | 0 | ✅ |
| Unknown Ventures | skip | skip | 0 | 0 | ✅ |
