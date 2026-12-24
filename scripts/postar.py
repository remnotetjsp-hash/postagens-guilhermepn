"""Publica no Instagram o próximo Reel da fila (pasta posts/).

Cada post fica em posts/AAAA-MM-DD_nome/ com:
  video.mp4   (o Reel) -- ou partes video.mp4.part00, part01... (juntadas aqui)
  capa.jpg    (capa do Reel)
  legenda.txt (texto do post; as linhas antes de "Vídeo:" são ignoradas)
O post sai quando a data da pasta já chegou e ele ainda não está em posted.txt.
"""
import os, sys, time, json, datetime, urllib.parse, urllib.request

API = 'https://graph.facebook.com/v21.0'
TOKEN = os.environ['IG_TOKEN']
IG_ID = os.environ.get('IG_USER_ID', '').strip()
REPO = os.environ['GITHUB_REPOSITORY']          # dono/repositorio
BRANCH = os.environ.get('GITHUB_REF_NAME', 'main')
RAW = f'https://raw.githubusercontent.com/{REPO}/{BRANCH}/'
DRY = os.environ.get('DRY_RUN') == '1'
TESTE_ENVIO = os.environ.get('DRY_RUN') == '2'   # envia e processa, mas NÃO publica


def call(method, path, **params):
    params['access_token'] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f'{API}/{path}'
    if method == 'GET':
        req = urllib.request.Request(url + '?' + data.decode())
    else:
        req = urllib.request.Request(url, data=data, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        sys.exit(f'Erro da API do Instagram ({e.code}): {body}')


def legenda(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    for i, l in enumerate(lines):
        if l.strip().lower().startswith('vídeo:') or l.strip().lower().startswith('video:'):
            lines = lines[i + 1:]
            break
    return '\n'.join(lines).strip()


def slides(pasta):
    return sorted(f for f in os.listdir(pasta) if f.startswith('slide') and f.endswith('.jpg'))


def esperar(cont):
    for _ in range(60):                      # até ~10 minutos processando
        st = call('GET', cont, fields='status_code,status')
        print('Status:', st.get('status_code'))
        if st.get('status_code') == 'FINISHED':
            return
        if st.get('status_code') == 'ERROR':
            sys.exit(f'O Instagram recusou o arquivo: {st}')
        time.sleep(10)
    sys.exit('Demorou demais para processar.')


def criar_carrossel(pasta, texto):
    if len(slides(pasta)) == 1:              # post de imagem única
        f = slides(pasta)[0]
        cont = call('POST', f'{IG_ID}/media', image_url=RAW + urllib.parse.quote(f'{pasta}/{f}'), caption=texto)['id']
        esperar(cont)
        return cont
    ids = []
    for f in slides(pasta):
        r = call('POST', f'{IG_ID}/media', image_url=RAW + urllib.parse.quote(f'{pasta}/{f}'), is_carousel_item='true')
        ids.append(r['id'])
    for i in ids:
        esperar(i)
    cont = call('POST', f'{IG_ID}/media', media_type='CAROUSEL', children=','.join(ids), caption=texto)['id']
    esperar(cont)
    return cont


def partes(pasta):
    return sorted(f for f in os.listdir(pasta) if f.startswith('video.mp4.part'))


def juntar(pasta):
    """Junta video.mp4.part00, part01... num único arquivo local."""
    alvo = f'/tmp/{os.path.basename(pasta)}.mp4'
    with open(alvo, 'wb') as out:
        for f in partes(pasta):
            out.write(open(os.path.join(pasta, f), 'rb').read())
    return alvo


def enviar_bytes(uri, arquivo):
    dados = open(arquivo, 'rb').read()
    req = urllib.request.Request(uri, data=dados, method='POST', headers={
        'Authorization': f'OAuth {TOKEN}', 'offset': '0', 'file_size': str(len(dados))})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f'Erro ao enviar o vídeo ({e.code}): {e.read().decode()}')


def publicar_video_inteiro(pasta):
    """Junta as partes em video.mp4 e sobe pro GitHub, para o Instagram baixar pelo link."""
    import shutil, subprocess
    shutil.move(juntar(pasta), f'{pasta}/video.mp4')
    print('Vídeo juntado:', os.path.getsize(f'{pasta}/video.mp4'), 'bytes')
    for cmd in (['git', 'config', 'user.name', 'postador'],
                ['git', 'config', 'user.email', 'postador@users.noreply.github.com'],
                ['git', 'add', f'{pasta}/video.mp4'],
                ['git', 'commit', '-m', f'Video inteiro: {pasta}'],
                ['git', 'push']):
        subprocess.run(cmd, check=True)
    for _ in range(30):                      # espera o link ficar no ar
        try:
            with urllib.request.urlopen(urllib.request.Request(RAW + urllib.parse.quote(f'{pasta}/video.mp4'), method='HEAD'), timeout=30) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        time.sleep(5)


def agenda():
    """agenda.txt: linhas 'AAAA-MM-DD pasta' (data manda mais que o nome); 'pular pasta' tira da fila."""
    datas, pular = {}, set()
    if os.path.exists('agenda.txt'):
        for l in open('agenda.txt', encoding='utf-8'):
            l = l.split('#')[0].split()
            if len(l) == 2:
                if l[0].lower() == 'pular':
                    pular.add(l[1])
                else:
                    datas[l[1]] = l[0]
    return datas, pular


def proximo():
    datas, pular = agenda()
    hoje = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).date().isoformat()
    feitos = set(open('posted.txt').read().split()) if os.path.exists('posted.txt') else set()
    if not os.path.isdir('posts'):
        return None
    pastas = [d for d in os.listdir('posts') if os.path.isdir(os.path.join('posts', d))]
    for d in sorted(pastas, key=lambda d: datas.get(d, d[:10])):
        p = os.path.join('posts', d)
        if d in feitos or d in pular:
            continue
        if (datas.get(d, d[:10]) <= hoje or TESTE_ENVIO) and (os.path.exists(os.path.join(p, 'video.mp4')) or partes(p) or slides(p)):
            return d
    return None


def achar_ig_id():
    """Sem o segredo IG_USER_ID, descobre a conta do Instagram ligada à Página."""
    contas = call('GET', 'me/accounts', fields='name,instagram_business_account{id,username}')
    for pg in contas.get('data', []):
        ig = pg.get('instagram_business_account')
        if ig:
            print('Instagram encontrado:', ig.get('username'), ig['id'])
            return ig['id']
    sys.exit('Nenhuma conta do Instagram ligada às Páginas deste token.')


def ja_postou_hoje():
    hoje = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).date().isoformat()
    return os.path.exists('ultimo_dia.txt') and open('ultimo_dia.txt').read().strip() == hoje


def cedo_demais():
    agora = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)
    return agora.hour < 16


def esperar_16h():
    """O agendador do GitHub pula muitas execuções. Se esta rodar antes das 16h (até 5h20 antes),
    ela espera dentro do próprio job até as 16h, atualiza o repositório e segue. Assim basta 1 execução no dia."""
    agora = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)
    alvo = agora.replace(hour=16, minute=0, second=0, microsecond=0)
    falta = (alvo - agora).total_seconds()
    if falta <= 0:
        return True
    if falta > 5 * 3600 + 20 * 60:
        return False
    print(f'Esperando {int(falta // 60)} min até as 16h de Brasília...', flush=True)
    time.sleep(falta + 5)
    os.system('git pull --rebase -q || true')
    return True


def main():
    global IG_ID
    if os.environ.get('GITHUB_EVENT_NAME') == 'schedule':
        if not esperar_16h():
            print('Ainda é cedo (antes das 10h40 de Brasília).'); return
        if ja_postou_hoje():
            print('Já postou hoje.'); return
    if not IG_ID:
        IG_ID = achar_ig_id()
    d = proximo()
    if not d:
        print('Nada para postar hoje.')
        return
    pasta = f'posts/{d}'
    texto = legenda(f'{pasta}/legenda.txt')
    if slides(pasta):
        print('Postando carrossel:', d, slides(pasta))
        if DRY:
            print(texto[:300]); return
        cont = criar_carrossel(pasta, texto)
    else:
        params = dict(media_type='REELS', caption=texto, share_to_feed='true')
        if partes(pasta) and not os.path.exists(f'{pasta}/video.mp4') and not DRY:
            publicar_video_inteiro(pasta)
        params['video_url'] = RAW + urllib.parse.quote(f'{pasta}/video.mp4')
        if os.path.exists(f'{pasta}/capa.jpg'):
            params['cover_url'] = RAW + urllib.parse.quote(f'{pasta}/capa.jpg')
        print('Postando Reel:', d)
        if DRY:
            print(json.dumps(params, ensure_ascii=False, indent=1)[:1500]); return
        cont = call('POST', f'{IG_ID}/media', **params)['id']
        esperar(cont)
    if TESTE_ENVIO:
        print('TESTE OK: vídeo aceito pelo Instagram. Nada foi publicado.'); return
    pub = call('POST', f'{IG_ID}/media_publish', creation_id=cont)
    print('Publicado! id =', pub.get('id'))
    with open('posted.txt', 'a') as f:
        f.write(d + '\n')
    # qualquer publicação (automática ou manual) conta como o post do dia: evita 2 posts no mesmo dia
    hoje = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).date().isoformat()
    open('ultimo_dia.txt', 'w').write(hoje + '\n')


if __name__ == '__main__':
    main()
