"""Política de privacidade: texto único, usado em dois lugares.

- Página pública `/privacidade` (src/seo_paginas.py), indexável, para buscadores
  e para a revisão do Google AdSense.
- Janela do dashboard (`abrirPrivacidade()` em dashboard/index.html), que busca
  `/privacidade?fragmento=1` e mostra o mesmo HTML.

Links internos usam `data-acao` (conta, sobre): no dashboard abrem a janela
correspondente; na página pública seguem o `href` (`/#conta`, `/#sobre`).
"""
from html import escape
from urllib.parse import quote

ATUALIZADA = "2027-01-01"
EMAIL_TITULAR = "brunokobi2@hotmail.com"


def html_politica(anuncios: bool) -> str:
    email = escape(EMAIL_TITULAR)
    mailto_lgpd = f"mailto:{email}?subject={quote('LGPD - pedido do titular')}"
    finalidade_anuncios = (
        'O site não vende dados. Para visitantes e contas grátis, o site exibe anúncios do Google AdSense '
        '(veja "Anúncios" abaixo); assinantes de um plano não veem anúncios.'
        if anuncios else "O site não vende dados e não faz publicidade.")
    cookies = (
        'Fora os cookies do Google AdSense para quem vê anúncios (veja "Anúncios"), o site não usa cookies de '
        "rastreamento nem ferramentas de análise de visitantes. Assinantes recebem um cookie simples "
        "(gv_sem_anuncio) que só serve para esconder os anúncios até o fim do plano."
        if anuncios else "O site não usa cookies de rastreamento nem ferramentas de análise de visitantes.")
    secao_anuncios = f"""
<div class="sec">Anúncios</div>
<p>Para visitantes e contas grátis, o site exibe anúncios do <b>Google AdSense</b>; quem assina um plano não vê anúncios. Fornecedores terceiros, incluindo o Google, usam cookies para exibir anúncios com base em visitas anteriores do usuário a este e a outros sites. Com os cookies de publicidade, o Google e os parceiros dele podem exibir e medir anúncios com base nas visitas a este site e/ou a outros sites na internet. Este site não envia ao Google dados das empresas consultadas, da sua conta ou do relatório.</p>
<p>Veja <a href="https://policies.google.com/technologies/partner-sites?hl=pt-BR" target="_blank" rel="noopener">como o Google usa dados de sites parceiros</a>, desative anúncios personalizados em <a href="https://adssettings.google.com" target="_blank" rel="noopener">Configurações de anúncios</a> e os cookies de outros fornecedores em <a href="https://www.aboutads.info/choices/" target="_blank" rel="noopener">aboutads.info</a>.</p>""" if anuncios else ""

    a, m, d = ATUALIZADA.split("-")
    return f"""<div class="politica">
<p class="atualizada">Como este site trata dados pessoais (Lei 13.709/2018 — LGPD) · atualizada em {d}/{m}/{a}</p>
<div class="sec">Quem é o responsável</div>
<p>Projeto independente mantido por <b>Bruno Kobi</b> (pessoa física), que atua como controlador e encarregado pelo tratamento de dados. Contato para qualquer assunto de privacidade: <a href="mailto:{email}">{email}</a>.</p>

<div class="sec">Finalidade</div>
<p>Reunir, numa consulta só, informações <b>públicas</b> sobre as empresas ativas da Grande Vitória (ES) para transparência, pesquisa, avaliação de risco de integridade antes de contratar ou se relacionar com uma empresa (due diligence) e prospecção comercial entre empresas. {finalidade_anuncios}</p>

<div class="sec">Se você cria uma conta</div>
<div class="lista">
<div class="item"><b>O que guardamos:</b> seu e-mail, o nome que o Google informa (se entrar com Google), a data do cadastro e do último acesso, os CNPJs cujo relatório você abriu no mês (para contar a cota) e as chaves de API que você criar (guardadas só de forma cifrada, sem como recuperar o valor).</div>
<div class="item"><b>Para quê:</b> só para identificar você, controlar a cota mensal de relatórios e permitir o uso pela API e pelo MCP (base legal: execução do serviço que você pediu, art. 7º, V). Não enviamos e-mail de marketing e não repassamos esses dados a ninguém.</div>
<div class="item"><b>Serviços envolvidos:</b> o Google, se você escolher entrar com Google, e o serviço que entrega o e-mail com o link de acesso, se escolher o link. O mantenedor recebe um aviso interno (Telegram) a cada novo cadastro, com o e-mail parcialmente oculto (ex.: fu***@gmail.com).</div>
<div class="item"><b>Se você assina um plano:</b> guardamos o plano, a validade e os pedidos (código, valor, data e situação), para liberar e conferir o pagamento. O pagamento é por Pix direto ao mantenedor; o site não recebe dados bancários nem de cartão.</div>
<div class="item"><b>Excluir:</b> em <a href="/#conta" data-acao="conta">Minha conta</a> → "Excluir minha conta", tudo isso é apagado na hora.</div>
</div>

<div class="sec">Quais dados pessoais aparecem</div>
<div class="lista">
<div class="item"><b>Sócios e administradores:</b> nome, qualificação e CPF mascarado, como a Receita Federal publica.</div>
<div class="item"><b>Cruzamentos de sócios com fontes públicas</b> (dívida ativa, servidor federal, sanções, PEP, candidaturas e doações eleitorais, programas sociais, listas internacionais etc.): sempre como <b>possível correspondência</b>, porque sem o CPF completo pode haver homônimo. O critério usado aparece junto.</div>
<div class="item"><b>Contato cadastral da empresa</b> (telefone, e-mail, endereço) informado à Receita. Em microempresas e MEI, pode ser o contato pessoal do titular.</div>
<div class="item"><b>Publicações judiciais:</b> nomes de partes e advogados que constam nas publicações oficiais do DJEN/CNJ em que a empresa aparece.</div>
<div class="item"><b>Site, redes sociais e WhatsApp</b> que a própria empresa publica no seu site.</div>
</div>

<div class="sec">De onde vêm e base legal</div>
<p>Todos os dados vêm de <b>fontes públicas oficiais</b> (lista completa em <a href="/#sobre" data-acao="sobre">Fontes de dados</a>) ou do site da própria empresa. O tratamento se apoia no <b>legítimo interesse</b> (art. 7º, IX, e art. 10) e nas regras para dados de acesso público (art. 7º, §§ 3º, 4º e 7º), respeitando a finalidade e o interesse público que justificaram a publicação original. Nenhum dado é comprado ou obtido de fonte privada.</p>

<div class="sec">Com quem os dados são compartilhados</div>
<div class="lista">
<div class="item"><b>Páginas públicas para buscadores</b> (Google e outros): cada empresa tem uma página só com dados cadastrais da Receita (nome, CNPJ, situação, porte, atividades e endereço). Telefone, e-mail, sócios, processos, dívidas e sanções não aparecem nelas. Em <b>MEI</b>, cujo endereço costuma ser a residência do titular, a página mostra só bairro e cidade, sem mapa. O CPF que a Receita coloca no fim do nome do MEI aparece mascarado em todo o site (***.123.456-**). A página pode ser retirada a pedido, pelo e-mail abaixo.</div>
<div class="item">O conteúdo do site é público, e também fica disponível pela <b>API</b>, pelo <b>servidor MCP</b> e como <b>banco de dados para download</b> no GitHub do projeto.</div>
<div class="item">Ao gerar o <b>Dossiê com IA</b> (só quando alguém clica no botão), dados da empresa e dos sócios são enviados ao serviço externo <b>OpenRouter</b> para redigir o parecer.</div>
<div class="item">A busca de <b>notícias</b> (sob demanda) consulta o Google Notícias e o GDELT com o nome da empresa.</div>
</div>

<div class="sec">Cookies e registros</div>
<p>{cookies} Quem entra na conta recebe um único cookie essencial de sessão (dura 30 dias ou até sair), usado só para manter o login. O servidor pode manter registros técnicos de acesso (como endereço IP, data e página) para segurança e funcionamento.</p>
{secao_anuncios}
<div class="sec">Seus direitos como titular (art. 18)</div>
<p>Você pode pedir <b>confirmação e acesso</b> aos dados, <b>correção</b> de dado incompleto ou errado (por exemplo, um homônimo atribuído a você), <b>oposição</b> ao tratamento e <b>eliminação</b> do que não for necessário à finalidade. Escreva para <a href="{mailto_lgpd}">{email}</a> dizendo o CNPJ ou a página e o que deseja. Em cada empresa, o link "Solicitar correção ou remoção" no fim da página já preenche o e-mail. A resposta vem em até 15 dias. Correções feitas aqui não alteram a fonte original: se o erro estiver lá, indicamos onde pedir a correção.</p>
<p>Você também pode reclamar à <b>Autoridade Nacional de Proteção de Dados (ANPD)</b>: <a href="https://www.gov.br/anpd" target="_blank" rel="noopener">gov.br/anpd</a>.</p>

<div class="sec">Qualidade dos dados</div>
<p>Os dados são atualizados periodicamente a partir das fontes, mas podem estar defasados ou conter erros de cruzamento (homônimos). Antes de qualquer decisão, confira a informação na fonte oficial indicada.</p>
</div>"""
