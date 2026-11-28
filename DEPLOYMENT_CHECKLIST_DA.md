# Installationsplan – dansk bruger

## Første deploy
- [ ] Opret privat GitHub-repository
- [ ] Upload projektmappen
- [ ] Opret Streamlit Community Cloud-bruger
- [ ] Forbind GitHub
- [ ] Deploy `app.py`
- [ ] Test dashboardet med demonstrationsforslag
- [ ] Godkend én papirhandel og kontrollér kontantbeholdning/historik

## IBKR – senere, paper-only
- [ ] Log ind i IBKR Client Portal og bekræft, at paper account er tilgængelig
- [ ] Vælg API-metode efter IBKR's aktuelle API-dokumentation
- [ ] Kør gateway/TWS i et sikkert miljø; undgå at eksponere gateway-porten offentligt
- [ ] Brug separat paper account
- [ ] Test ordretyper manuelt i TWS før API-automatisering
- [ ] Hold live-konti og live-credentials helt ude af v1

## Sikkerhed
- Brug aldrig API-nøgler med withdrawal-rettigheder
- Gem secrets i hosting-platformens secret manager
- Brug IP-allowlisting hvis udbyderen understøtter det
- Slå MFA til på GitHub, IBKR, hosting og børs
- Tilføj login, audit log, backup og nødstop før nogen konto forbindes
