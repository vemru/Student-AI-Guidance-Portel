# Font Licenses

All fonts in this directory are SIL Open Font License 1.1 (OFL 1.1),
free to bundle. Files downloaded once from Google Fonts (fonts.googleapis.com
CSS API with a browser User-Agent, then per-subset WOFF2 from fonts.gstatic.com);
the app itself never requests external hosts at runtime.

| File(s) | Family / weights | Subsets | Source |
| --- | --- | --- | --- |
| fraunces-500-latin.woff2, fraunces-500-latin-ext.woff2 | Fraunces 500 (also used for 600) | latin, latin-ext | Google Fonts CSS API |
| nunitosans-400-latin.woff2, nunitosans-400-latin-ext.woff2 | Nunito Sans 400 (also used for 600/700) | latin, latin-ext | Google Fonts CSS API |
| courierprime-400-latin.woff2, courierprime-400-latin-ext.woff2 | Courier Prime 400 | latin, latin-ext | Google Fonts CSS API |
| courierprime-700-latin.woff2, courierprime-700-latin-ext.woff2 | Courier Prime 700 | latin, latin-ext | Google Fonts CSS API |

| License text | License |
| --- | --- |
| fraunces-OFL.txt | SIL Open Font License 1.1 |
| nunitosans-OFL.txt | SIL Open Font License 1.1 |
| courierprime-OFL.txt | SIL Open Font License 1.1 |

Note: Fraunces 500/600 and Nunito Sans 400/600/700 resolve to identical WOFF2
(variable fonts); one file is reused for all three weights via separate
@font-face blocks pointing at the same file, to stay under the 350KB budget.
