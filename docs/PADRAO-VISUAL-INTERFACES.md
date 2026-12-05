# Padrão de estilo das interfaces — Mosaic Sistemas e Soluções

Versão do padrão: **2026-11** · Atualizado em 24/11/2026

Todos os sistemas Mosaic (Postos, Escritório, Emissores, Controle, Açaí, Simples, Pós-Venda…) seguem o mesmo padrão. O cliente reconhece a marca e já sabe onde fica cada coisa: o menu à esquerda, o título da tela no topo e as ações à direita.

**Referências vivas:**
- HTML puro: **Mosaic Postos** 1.2.178/1.2.179 (`css/style.css`, `js/anima.js`).
- Next.js: **Mosaic Escritório** (`globals.css`, `ui/card.tsx`, `ui/button.tsx`, `shared.tsx`, `layout/app-shell.tsx`, `anima-kpis.tsx`).
- Arquivos prontos: skill `mosaic-padrao-visual` (`~/.claude/skills/mosaic-padrao-visual/assets`).

Num sistema novo, parta desses arquivos. Só crie um componente novo quando o padrão não cobrir o caso, e use as mesmas cores, raios e sombras.

---

## 1. Marca

| Item | Regra |
|---|---|
| Nome | **Mosaic Sistemas e Soluções** (no texto, "Mosaic"; nunca "Mosaico") |
| Logo | Modernizada, `logo-mosaic.png` **900×258**, dentro de uma caixa branca arredondada (`rounded-[10px] bg-white px-3 py-2.5`) no menu e no login |
| Logo em fundo escuro | `logo-mosaic-fundo-escuro.png` (900×239), só quando fica sem a caixa branca |
| Ícone / favicon | Só o símbolo, em fundo azul-noite (`assets/logo/app/`) |
| Proibido | Recolorir, distorcer ou aplicar sobre foto |
| Suporte | WhatsApp **(22) 99838-6543**, `https://wa.me/5522998386543` |
| Fontes originais | `Documents\Mosaic\Marca-Mosaic` |

**Cores pela logo do cliente:** quando o sistema usa a marca do escritório ou da loja, o menu, os botões, os PDFs e os gráficos usam a paleta da logo dele. Sem logo (ou com logo sem cor), vale o padrão Mosaic. Nesses sistemas, troque só a estrutura e o movimento, nunca a cor do cliente. Sistemas com roupagem Mosaic fixa (ex.: Despachante) usam sempre as cores da Mosaic.

---

## 2. Cores

| Token | Hex | Uso |
|---|---|---|
| `navy` | `#1a0b8f` | Botão primário, destaque, avatar, números de passo |
| `navy-deep` | `#0f0766` | Fundo do modal (35%) |
| `side` | `#141733` | Menu lateral e login: azul-noite **plano**, sem degradê |
| `side-active` | `#242a55` | Item ativo do menu (com o ícone em `mint`) |
| `side-ink` / `side-dim` | `#c7ccea` / `#8389b8` | Texto do menu / rótulos de grupo e ícones parados |
| `blue` | `#1e5aae` | A única ação principal da topbar, links e série 1 dos gráficos |
| `sky` | `#4fa3de` | Foco do campo (borda + anel de 3px a 18–20%) e informação |
| `teal` | `#2fbf9b` | Sucesso de marca e série 2 dos gráficos |
| `mint` | `#7fe0c8` | Ícone ativo ou em hover no menu, links sobre o azul-noite |
| `graphite` | `#262626` | Toast neutro |
| `silver` | `#9aa3ae` | Indicadores neutros ou desligados |
| `background` | `#f6f7fb` | Fundo das telas |
| `ink` | `#15182a` | Texto |
| `ink-2` | `#4b5165` | Texto secundário, rótulos de campo, títulos de seção |
| `muted` | `#7c8397` | Descrições, dicas, cabeçalho de tabela |
| `border` | `#e9ecf3` | Bordas e linhas |
| `success` | `#1fa981` | OK, pago, autorizado |
| `warning` | `#e8a317` (texto `#a86f00`) | Pendente, a vencer, atenção |
| `destructive` | `#e5484d` | Erro, vencido, rejeitado, excluir |

- **Selos e chips:** a cor da situação sobre um fundo da mesma cor a 8–14% (ex.: `bg-success/[0.12] text-success`).
- **Degradê:** só nas barras de progresso (`blue → teal`, `.bar-mosaic`). O menu, o item ativo, o login e os botões não têm degradê.

---

## 3. Tipografia

- **Plus Jakarta Sans** (400–800) em todo o texto.
- **Sora** (500–700) nos números grandes (KPIs, totais): `font-num` / `var(--font-num)`.
- Base de 14px.

| Elemento | Tamanho / peso |
|---|---|
| Título da tela (topbar) | 21px / 700 |
| Título de card | 15,5px / 700 |
| Texto | 13–13,5px |
| Descrições e dicas | 12–12,5px |
| Rótulos de grupo, coluna e KPI | 10,5–12px, CAIXA ALTA, espaçamento de 0,05–0,12em |
| Valor do KPI | Sora 24px |

Títulos com `letter-spacing: -0.01em`. Se a fonte cair para Arial, o carregamento da fonte está errado.

---

## 4. Formas, sombras e espaço

| Elemento | Raio |
|---|---|
| Card | 12px |
| Botão / campo | 9px |
| Item do menu | 8px |
| Selo | 6px |
| Modal | 16px |

- **Card:** borda fina inteira (`#e9ecf3`) e sombra leve `0 1px 2px rgba(17,22,55,.05)`. No hover sobe 2px, com sombra `0 10px 34px rgba(17,22,55,.10)`.
- **Botão:** plano. No hover clareia (`brightness 1.06–1.08`) e ganha a sombra `0 4px 14px rgba(17,22,55,.12)`. No clique afunda 1px.
- **Espaço:** margem lateral de 28px (16px no celular), 16px entre os cards e 26px antes de cada título de seção.
- **Campo:** 36px de altura.

---

## 5. Esqueleto das telas

**Tela interna**
- **Sidebar** azul-noite de 250px, fixa. Abaixo de 1024px (Next) ou 860px (CSS), vira gaveta.
- **Topbar** branca e fixa:
  - à esquerda, o **título e uma frase de descrição** da tela;
  - à direita, os seletores (empresa, competência), o manual, o usuário e **uma** ação principal em `blue`.
- A página não repete o título: começa direto no conteúdo, com a barra de ações (`PageActions`) à direita quando houver.

**Menu lateral**
- O fundo `#141733` é plano. O texto usa `#c7ccea`; os ícones de linha (lucide, 16px) usam `#8389b8` e ficam mint no hover, deslizando 1px.
- **Item ativo:** `#242a55` com o ícone mint, sem degradê e sem sombra.
- **Recolhido por grupo:** a barra mostra só os grupos (Fiscal, Financeiro, Cadastros…). Ao clicar, os itens abrem num **painel ao lado da barra**, igual em todos os grupos.
  - Grupo com um item só vira link direto.
  - O grupo da tela atual fica destacado, e o painel fecha ao navegar.
  - Na gaveta do celular, os itens abrem embaixo.
  - A barra `sticky` precisa de `z-index`.
- **Sistema** é sempre o último grupo (Configurações, Usuários, Licença).
- Relatório importante tem item próprio, com o nome que o contador procura (a DRE não fica escondida em "Demonstrações").
- Acima do rodapé fica a pílula de situação: bolinha teal = conectado, warning = atenção, destructive = falha.
- **Rodapé da sidebar e do login:** nome do sistema, `v{versão} · {fase}` (0.x = "Versão de testes", ≥ 1.0 = "Produção"), "Manual do usuário", "Desenvolvido por: Mosaic Sistemas e Soluções" e o WhatsApp.

---

## 6. Componentes

### KPIs (dashboard)
- Grade `auto-fill` de 210px.
- **Ponto de acento** de 7px na cor do indicador, antes do rótulo (substitui a antiga faixa colorida). Pulsa no hover.
- O valor em Sora 24px faz uma **contagem que sobe** ao abrir a tela: 650 ms e termina no valor exato. Texto e zero não animam. No React, a animação mexe só no `nodeValue`, nunca no `innerHTML`.
- Rodapé com o chip de variação: ▲ verde / ▼ vermelho.
- Depois dos KPIs vêm o `SectionTitle` (13px, caixa alta, `ink-2`, com linha até o fim) e os cards de gráficos e listas.

### Listagem / tabela
- Card com cabeçalho: título e dica à esquerda; filtros e abas em pílula à direita.
- Cabeçalho da tabela cinza-claro, em caixa alta, com as linhas acendendo suavemente no hover.
- **Valores:** a coluna começa à esquerda, e o número fica num espaço de largura fixa alinhado à direita, com `tabular-nums`, para as **vírgulas ficarem uma embaixo da outra**.
  - Componentes `Alinhado`, `Dinheiro` e `Percentual`: `inline-block text-right tabular-nums`, largura mínima de 9rem.
  - Use `rem`, nunca `ch` ou `em`.
  - Valor no meio de uma frase não usa o componente.
- A situação aparece como selo com bolinha; as ações da linha são botões `ghost` ou `outline` pequenos, à direita.
- Rodapé de totais em negrito.

### Formulário
- Grade de `Field`: rótulo 12px/600 `ink-2`, campo de 36px e dica ou erro embaixo.
- Campos de valor: `w-[9rem] text-right`, para a vírgula bater com a do total.
- Campos relacionados ficam agrupados em cards ou abas.
- Botões no fim, à direita: **Cancelar** (`outline`) e depois **Salvar** (primário).
- Erro de validação aparece no próprio campo; erro do servidor vai em `toast.error`.

### Modal e detalhe
- **Modal:** fundo navy-deep a 35% com desfoque leve, cartão branco com raio de 16px, título e descrição no cabeçalho, e Cancelar + ação no rodapé.
- **Exclusão:** botão `destructive` e uma frase dizendo o que será perdido.
- **Detalhe com muita informação** (itens, apontamentos): abre em **tela cheia**, não numa gaveta estreita.
  - `SheetContent w-full max-w-none`, com o conteúdo em `mx-auto max-w-7xl`.
  - Cabeçalho em várias colunas, sem `truncate`.
  - Fecha pelo X ou pelo Esc.

### Avisos (toast)
`sonner` no canto inferior direito. Sucesso curto ("Salvo"); erro com a mensagem do servidor dizendo o que fazer.

---

## 7. Mascote: Lili

A mascote dos sistemas Mosaic é a **Lili**, não o Mosi. Um sistema antigo que ainda mostra o Mosi é trocado quando for mexido. Um sistema com marca de distribuidor usa a assistente do distribuidor (na Ponto, a **Ana**).

- Kit: `Marca-Mosaic\mascote\lili\sistemas` → `public/lili/`. Componentes `LiliAviso` / `LiliPose`.
- **Avisos de pendência** (mensagem sem resposta, fila, prazo ou certificado vencendo, liberação pendente): a pose fica à **esquerda** e o texto vem num balão, no tom de fala dela. Ex.: "Tem 3 mensagens esperando resposta há mais de 10 minutos."

| Situação | Pose |
|---|---|
| Mensagem não respondida | `mensagem` |
| Prazo, vencimento, atraso | `atencao` |
| Tudo em dia | `sucesso` / `joinha` |
| Lista vazia | `vazio` |
| Erro | `ops` |
| Carregando | `processando` / `trabalhando` |
| Página não encontrada | `pensando` |
| Login / boas-vindas | `ola` |
| Explicação / ajuda | `explicando` |
| Novidade da versão | `novidade` |
| Cobrança / mensalidade | `pagamento` |
| Relatório | `relatorio` |
| Senha / certificado | `seguranca` |

- **"Pergunte à Lili"** com as falas gravadas, nos sistemas que têm essa função.
- A Lili não muda a regra de quando o aviso aparece nem os números. Sistema que não tem esse tipo de aviso não ganha um inventado.

---

## 8. Movimento e micro-interações

O bloco fica no fim do CSS e é igual em todos os sistemas:
- **Tela:** entrada suave (`viewEntra`, 0,28s, sobe 8px).
- **Cards:** elevação no hover; numa `.grid`, entram escalonados (0,04s por card).
- **KPI:** o ponto pulsa no hover e o valor faz a contagem.
- **Tabela:** as linhas acendem com transição de 0,12s.
- **Botões:** resposta tátil (clareiam e afundam).
- **Modal:** fade com leve zoom só no HTML puro. **No Radix, não anime `[role=dialog]`**, porque isso tira o modal do centro.
- **Menu:** o ícone desliza 1px.
- **Tudo desligado em `prefers-reduced-motion: reduce`.**

O movimento é só visual: nunca muda número, regra, rota ou texto.

---

## 9. Telas especiais

- **Login / liberação:** tela inteira em `#141733`, logo na caixa branca (256px), cartão branco central de 440px e rodapé com versão, desenvolvedor, WhatsApp e manual. A ordem é **login → cadastro da empresa → licença**; o usuário `demonstracao` nunca pede licença.
- **Tela cheia operacional** (PDV, caixa): sem menu, fundo `background`, atalhos visíveis nos botões (F2, F4…) e indicador de situação com bolinha ("Operando Online" teal / "Operando em Contingência" destructive).
- **Emissão de documento fiscal:** layout de balcão.
  - Cabeçalho navy, depois a linha de digitação do item (Enter passa ao campo seguinte e grava).
  - Grade de itens, faixa de totais com o total em navy e abas recolhidas (pagamento, transporte, impostos, informações).
  - Barra fixa: **F8 Emitir · F9 Prévia · F3 Limpar · Esc Sair**. F5 não serve de atalho.
  - Depois de autorizar, perguntar se quer imprimir ou salvar e se vai emitir o próximo documento. Erros em português, com atalho para o campo.
- **DANFE:** o mesmo layout em todos os sistemas (o do Emissor de NF-e). Valor unitário com 2 casas.
- **Relatórios contábeis:** layout clássico A4 em preto e branco, com o cabeçalho Empresa / C.N.P.J. / Período, número da folha, faixas cinza e assinaturas da empresa e do escritório. O holerite segue o recibo de pagamento tradicional. Ficam fora desse layout: documentos com modelo oficial (DANFE, guias) e a apresentação gerencial ao cliente.
- **Impressão / PDF:** logo completa no cabeçalho e título em navy; sidebar e topbar escondidas (`print:hidden` / `@media print`).

---

## 10. Conteúdo e textos

- Português do Brasil, na linguagem de quem trabalha em escritório ou comércio, não de programador: "Salvar", "Cancelar", "Excluir", "Nova NF-e", "Cadastrar empresa".
- Datas `dd/mm/aaaa`; valores `R$ 1.234,56` (`formatBRL`); CPF e CNPJ com máscara (`formatDocumento`).
- Toda tela tem uma frase `sub` dizendo o que ela faz. Toda mensagem de erro diz o que fazer.
- **Sem cara de IA:**
  - nada de emoji, "✨", "Novo ✨", texto em degradê, brilho ou bolhas;
  - "assistente" ou "resposta sugerida", nunca "IA" nos rótulos;
  - ícones lucide, nunca emoji na interface;
  - resultados em gráfico interativo (velocímetro, linha com cursor, rosca, barras), com a tabela recolhida embaixo.
- **Nada vazio:** o menu e as seções só aparecem quando há fonte de dado. Esconder é melhor que mostrar vazio. Uma lista realmente sem registros usa o `EmptyState` com a Lili e a próxima ação.
- **Divulgação** (site, Instagram, capturas): CPF, CNPJ, chave de acesso, placa, telefone e endereço saem mascarados com "•". Isso não vale para a tela do sistema em uso.

---

## 11. Conferência antes de entregar uma tela

- [ ] Logo modernizada na caixa branca (proporção 900×258) ou logo e cores do cliente, quando for o caso
- [ ] Menu plano `#141733`, recolhido por grupo, item ativo `#242a55` com ícone mint
- [ ] Título e descrição na topbar, sem repetir na página; só uma ação `blue`
- [ ] KPIs com ponto de acento e contagem; números grandes em Sora
- [ ] Cards com borda fina e sombra leve
- [ ] Valores com as vírgulas alinhadas (`tabular-nums`, largura fixa em rem)
- [ ] Selos com as cores de situação certas
- [ ] Lili nos avisos de pendência, nas listas vazias e nos erros (nada de Mosi)
- [ ] Sem emoji, sem "IA" e sem seção vazia
- [ ] Movimento desligando com `prefers-reduced-motion`
- [ ] Plus Jakarta Sans carregando
- [ ] Funciona no celular (menu vira gaveta, grades viram uma coluna)
- [ ] Rodapé com a versão e o WhatsApp de suporte
- [ ] CSS com `?v=` no `<link>` subiu de número (HTML puro)
