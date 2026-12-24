# Estilo "Pintura Documental" (prompts)

Criado a partir da observação do visual de um vídeo de referência. Ainda **não testado gerando imagens**.
Os prompts ficam em inglês porque os geradores de imagem respondem melhor assim.

## 1. Prompt de estilo (cole no começo de TODA imagem, sem mudar nada)

```
Traditional oil painting in a painterly realism style, mid-century American editorial illustration feel.
Thick visible brushstrokes and canvas texture, especially in skies, walls and floors.
Cinematic chiaroscuro: warm amber light from lamps, windows or a low sunset against cool slate-blue and grey shadows.
Muted earthy palette (rust, ochre, walnut brown, steel blue). Rich environmental detail, strong sense of depth.
Serious, nostalgic, documentary mood. 16:9 landscape, full bleed, no frame.
Keep the lower fifth of the picture calm and darker, free of faces and key objects.
No text, no letters, no logos, no watermark, no resemblance to any real person.
Scene:
```

## 2. Como escrever a cena (o que muda de imagem para imagem)

`[enquadramento] + [quem] + [fazendo o quê] + [onde] + [época] + [clima/luz]`

## 3. Os 6 tipos de cena do formato (troque o que está entre colchetes)

**Abertura de lugar (plano aberto)**
```
Wide elevated view of [town / place] in [year], [vehicles or river or streets] crossing the foreground, [landmark] in the hazy distance, overcast textured sky, wet ground reflecting warm street lamps.
```

**Gente trabalhando (grupo)**
```
Eye-level wide shot inside [workshop / factory / kitchen / farm] in [year], a group of [workers] gathered around [main object], tall windows with shafts of light, steel beams and hanging lamps.
```

**Duas pessoas concentradas (médio)**
```
Medium shot of two [professionals] leaning over [plans / object] on a worn wooden bench, one pointing at a detail, a single hanging lamp casting warm light, tools around them.
```

**Reunião / poder**
```
Tense [boardroom / office] in [year], [people] in suits around a long polished table, one standing and gesturing, tall windows with a blue dusk city outside, warm desk lamps.
```

**Objeto símbolo (close)**
```
Close-up still life of [object that stands for the idea] on a scarred workbench, [two related items] beside it, one warm light from the side, deep shadows, cold window in the background.
```

**Abandono / consequência**
```
[Abandoned factory / locked gate / empty room / pile of discarded products], cold dusk light, peeling paint and rust, one small warm light far away, no people.
```

## 4. Para a IA transformar seu roteiro em cenas

Cole no ChatGPT ou no Claude, seguido do roteiro:

```
Split the script below into shots of one sentence or clause each (about 5 to 6 seconds of narration).
For every shot write ONE image scene showing exactly what is being said at that moment:
framing, who, doing what, where, which era, light. Alternate wide, medium and close shots.
Keep the same main characters consistent by describing age, hair and clothes the same way every time.
If the sentence is abstract, use a concrete symbolic object or situation.
Never ask for text, signs, logos or real people's faces.
Output one numbered line per shot, each starting with the STYLE block I give you, followed by the scene.
STYLE: <cole aqui o bloco da seção 1>
SCRIPT:
```

## 5. Legenda e cartões (não são gerados por IA)

- **Legenda:** MAIÚSCULAS, fonte sem serifa pesada (parece Lato Black), branca com contorno preto, a palavra que está sendo falada em amarelo, 3 a 5 palavras por vez, centralizada embaixo.
- **Cartões de gráfico:** fundo azul quase preto com grade fina, rótulo pequeno dourado, título grande branco em fonte estreita, destaques em dourado e coral. Poucos (encontrei dois em 12 minutos).
- **Movimento:** zoom lento e discreto, corte seco, uma imagem nova a cada 5 a 6 segundos.
