# Política de segurança

## Como avisar uma falha

Por favor, **não** abra uma issue pública com os detalhes de uma falha de segurança.

Use o aviso privado do GitHub: **Security › Report a vulnerability** neste repositório.
Se essa opção não aparecer, abra uma issue dizendo apenas que precisa de um contato privado, e o responsável vai responder.

Informe os arquivos afetados, como reproduzir e o impacto. Você recebe a confirmação assim que o responsável puder
analisar; é um projeto mantido de forma voluntária, sem prazo de resposta garantido.

## Escopo e como o projeto é protegido

- O servidor do estúdio só escuta em `127.0.0.1` e confere o cabeçalho `Host`. Expor o estúdio na rede não é suportado.
- As chaves de API ficam no seu computador, em `dados/chaves.json`, e vão para os processos filhos como variáveis de
  ambiente. Elas nunca podem aparecer em log, ser gravadas em pastas de projeto ou enviadas ao Git.
- `dados/flow_contas/` guarda perfis do Chrome com login (cookies de sessão). Trate essa pasta como um cofre de senhas.
- Os componentes de cena criados pela IA (K90) são filtrados antes do render (sem rede, armazenamento, timers ou URLs
  externas) e rodam em um navegador invisível com uma política de segurança de conteúdo restrita. Avisos de como burlar
  isso fazem parte do escopo.

## Se uma chave vazar

Apagar a chave do código atual **não** apaga do histórico do Git. Primeiro revogue ou troque a chave no serviço
(Fish Audio, Google AI Studio, DeepSeek, Pexels, Pixabay, DarkPlanner) e só depois limpe o histórico.

## Versões com suporte

Só o último commit da `main` recebe correções.
