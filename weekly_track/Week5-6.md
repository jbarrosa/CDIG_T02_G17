# Semanas 5 e 6 — Correção de fase, equalização e campo SIGNAL

## Correção de fase (Secção 2.5)

### Porque é preciso corrigir a fase

Quando o sinal chega à FFT, a sincronização feita pelos blocos Sync Short e Sync Long ainda não é perfeita. Sobra
sempre um pequeno erro de frequência, que faz a fase de todos os subportadores rodar um pouco de símbolo para
símbolo. Além disso, o emissor e o recetor têm relógios de amostragem diferentes, por isso o instante em que
amostramos vai escorregando ao longo da trama. Esse escorregamento aparece, depois da FFT, como um erro de fase que
cresce linearmente com o índice do subportador. Um alinhamento que comece umas amostras antes do sítio ideal tem o
mesmo efeito.

Em BPSK e QPSK a informação está na fase de cada subportador. Se o erro de fase se for acumulando, a constelação
começa a rodar e, a partir de certa altura, os símbolos são decididos para o lado errado. Por isso a fase tem de ser
corrigida em cada símbolo.

### Como se estima o erro

O 802.11 reserva quatro subportadores para pilotos, nas posições −21, −7, 7 e 21 (índices 11, 25, 39 e 53 do vetor de
64 à saída da FFT). Os pilotos transportam valores BPSK conhecidos, {1, 1, 1, −1}, multiplicados por uma polaridade
que muda de símbolo para símbolo segundo uma sequência de 127 valores. Para saber que polaridade esperar, o recetor
tem de saber em que símbolo da trama está, e é para isso que usa a tag que o Sync Long coloca no início da trama.

No código, isto está no `frame_equalizer_impl.cc`. Para cada símbolo, o bloco lê a polaridade
(`p = POLARITY[(d_current_symbol - 2) % 127]`) e multiplica cada piloto recebido pelo valor que devia ter sido
enviado. Se não houvesse erro, os quatro resultados teriam fase zero. A fase da soma dos quatro dá o erro comum:

```cpp
beta = arg(c[11]·p + c[25]·p + c[39]·p + c[53]·(−p))
```

O bloco também compara os pilotos do símbolo atual com os do símbolo anterior (`d_prev_pilots`). A rotação entre os
dois dá o erro de frequência residual, `er`, que é suavizado ao longo da trama com `d_er = 0.9·d_er + 0.1·er` para
não reagir demasiado ao ruído de um só símbolo.

O artigo descreve a mesma ideia como uma regressão linear sobre a fase dos quatro pilotos: a ordenada na origem é o
erro comum a todos os subportadores, e o declive é a parte que cresce com a frequência.

### Como se corrige

A correção é aplicada aos 64 valores complexos do símbolo, ou seja, a todos os subportadores, antes da equalização.
Primeiro, cada subportador i é multiplicado por uma rampa de fase que compensa o escorregamento do relógio:

```cpp
exp(j·2π·d_current_symbol·80·(d_epsilon0 + d_er)·(i − 32)/64)
```

Esta rampa é maior para subportadores mais afastados do centro e cresce com o número do símbolo. Depois, todos os
subportadores são multiplicados por `exp(−j·beta)`, o que retira o erro comum.


## Equalização (OFDM Equalize Symbols)

### O que faz o bloco

O OFDM Equalize Symbols é o primeiro bloco a trabalhar no domínio da frequência. Na versão atual do `gr-ieee802-11`
chama-se OFDM Frame Equalizer. Além de corrigir a fase, é ele que compensa o efeito do canal.

Cada subportador chega com uma amplitude e uma fase alteradas pelo canal (multipercurso, filtros do hardware). Como os
dois símbolos LT do preâmbulo são conhecidos, o bloco compara o que recebeu em cada subportador com o que devia ter
recebido e obtém uma estimativa da resposta do canal. A partir daí, cada símbolo de dados é dividido por essa
estimativa. No fim, o bloco descarta o subportador DC, as guardas e os pilotos, e passa adiante só os 48 subportadores
de dados.

### Porque estava limitado a BPSK e QPSK

Na versão do artigo, o bloco não media a amplitude do canal. Assumia que a amplitude dos subportadores tinha uma forma
de *sinc* e corrigia com base nisso. Os autores notaram que essa forma mudava conforme o emissor, por isso a correção
não era fiável.

Para BPSK e QPSK isto não é grave, porque a informação está só na fase e um erro de amplitude não muda a decisão. Em
16-QAM e 64-QAM a amplitude também distingue os pontos da constelação, por isso um erro de amplitude leva a erros de
decisão. O código atual resolveu isto: estima o canal com o LTS, oferece vários algoritmos (LS, LMS, Comb e STA) e já
suporta 16-QAM e 64-QAM.

### Outras funções do bloco

Na versão atual, o equalizador também descodifica o campo SIGNAL. No artigo isso era feito por um bloco à parte, o
OFDM Decode Signal. O bloco verifica se o RATE é válido e se a paridade está certa, e descarta a trama se não estiver.
Com o RATE e o LENGTH calcula quantos símbolos a trama tem, ignora o que vem a seguir, e põe tags com o comprimento, a
codificação, a SNR e o CFO para o bloco de descodificação. É também aqui que é feita a decisão de cada subportador
segundo a modulação da trama.

## Tramas 802.11 e campo SIGNAL (Secção 2.7)

### Como se delimita uma trama

O preâmbulo (STS + LTS) indica onde começa a trama, o campo LENGTH do SIGNAL diz quantos
bytes vêm a seguir, e o FCS (um CRC de 32 bits) no fim da trama MAC permite confirmar que chegou sem erros.

A trama da camada física (PPDU) tem esta estrutura:

| Preâmbulo | SIGNAL | SERVICE | PSDU (trama MAC) | Tail | Pad |
|---|---|---|---|---|---|
| 16 µs | 1 símbolo | 16 bits | variável | 6 bits | até completar o último símbolo |

Dentro do PSDU está a trama MAC do 802.11:

| Frame Control | Duration/ID | Address 1 | Address 2 | Address 3 | Sequence Control | (Address 4) | Corpo | FCS |
|---|---|---|---|---|---|---|---|---|
| 2 B | 2 B | 6 B | 6 B | 6 B | 2 B | 6 B | variável | 4 B |

O SIGNAL é sempre enviado em BPSK com rate 1/2, a forma mais robusta, e sem scrambling, para que qualquer recetor o
consiga ler. O SERVICE e a trama MAC vão no campo DATA, já na modulação que o SIGNAL indica e com scrambling. Em todos
os campos, os bits são enviados do menos significativo para o mais significativo.

### O que é o campo SIGNAL

O SIGNAL é o primeiro símbolo OFDM depois do preâmbulo e tem 24 bits:

| RATE | Reservado | LENGTH | Paridade | Tail |
|---|---|---|---|---|
| 4 bits | 1 bit | 12 bits | 1 bit | 6 bits a zero |

O RATE indica a modulação e a taxa de código usadas no resto da trama, e o LENGTH o número de bytes do PSDU. O bit de
paridade é uma paridade par sobre os 17 primeiros bits, e os 6 bits de tail servem para o descodificador.

Sem esta informação o recetor não saberia como desmodular nem como descodificar o payload, nem quando a trama acaba. O
número de símbolos de dados calcula-se a partir dos dois campos:

  N_sym = ⌈(16 + 8·LENGTH + 6) / N_DBPS⌉

onde N_DBPS é o número de bits de dados por símbolo para o RATE indicado. Os 16 são os bits do SERVICE e os 6 os da
tail.

### Como é codificado

Os 24 bits passam por um código convolucional de rate 1/2 com comprimento de restrição 7, o que dá 48 bits. Os 6 bits
de tail a zero levam o codificador ao estado zero no fim. Os 48 bits são depois *interleaved* e mapeados em BPSK nos 48
subportadores de dados, formando um único símbolo OFDM. Ao contrário dos dados, o SIGNAL não passa pelo scrambler.
