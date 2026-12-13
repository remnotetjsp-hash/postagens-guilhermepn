"""Mostra o ID da conta do Instagram ligada às páginas do token (não mostra o token)."""
import os, json, urllib.request
t = os.environ['IG_TOKEN']
u = f'https://graph.facebook.com/v21.0/me/accounts?fields=name,instagram_business_account{{id,username}}&access_token={t}'
d = json.load(urllib.request.urlopen(u))
for p in d.get('data', []):
    ig = p.get('instagram_business_account')
    print(f"Página: {p['name']}  ->  Instagram: {ig['username'] + '  ID: ' + ig['id'] if ig else 'nenhum Instagram ligado'}")
if not d.get('data'):
    print('O token não enxerga nenhuma página. Confira as permissões.')
