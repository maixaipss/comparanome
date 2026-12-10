import unicodedata
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(
    page_title="Popularidade de Nomes - IBGE",
    layout="wide",
)

BASE_URL = "https://servicodados.ibge.gov.br/api/v2/censos/nomes"


def normalizar_nome(nome: str) -> str:
    # Remove acentos e espacos extras para evitar erro na rota da API
    texto = unicodedata.normalize("NFD", nome.strip())
    sem_acento = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return sem_acento.lower()


@st.cache_data(ttl=3600)
def buscar_frequencia_decadas(nome: str):
    nome_limpo = normalizar_nome(nome)
    if not nome_limpo:
        return None, "Informe um nome valido."

    try:
        resp = requests.get(f"{BASE_URL}/{nome_limpo}", timeout=10)
        resp.raise_for_status()
        dados = resp.json()
    except requests.exceptions.Timeout:
        return None, "Tempo limite esgotado ao conectar com o IBGE."
    except requests.exceptions.RequestException as err:
        return None, f"Falha na comunicacao com a API: {err}"
    except ValueError:
        return None, "Resposta invalida recebida do servidor."

    if not dados:
        return None, f"Nenhum registro encontrado para '{nome}'."

    registro = dados[0]
    df = pd.DataFrame(registro["res"])
    # Limpa colchetes da string de periodo retornada pelo IBGE
    df["periodo"] = df["periodo"].str.replace("[", "", regex=False).str.replace(",", " - ")
    df["nome"] = registro["nome"]
    return df, None


@st.cache_data(ttl=3600)
def buscar_estados():
    try:
        resp = requests.get(
            "https://servicodados.ibge.gov.br/api/v1/localidades/estados",
            timeout=10,
        )
        resp.raise_for_status()
        estados = resp.json()
        return {item["id"]: f"{item['nome']} ({item['sigla']})" for item in estados}
    except Exception:
        return {}


@st.cache_data(ttl=3600)
def buscar_frequencia_estados(nome: str):
    nome_limpo = normalizar_nome(nome)
    estados_map = buscar_estados()
    resultados = []

    try:
        for uf_id, uf_nome in estados_map.items():
            resp = requests.get(
                f"{BASE_URL}/{nome_limpo}",
                params={"localidade": uf_id},
                timeout=8,
            )
            if resp.status_code == 200:
                dados = resp.json()
                if dados:
                    total_uf = sum(item["frequencia"] for item in dados[0]["res"])
                    resultados.append({"Estado": uf_nome, "Frequencia": total_uf})
    except requests.exceptions.RequestException:
        return pd.DataFrame()

    if not resultados:
        return pd.DataFrame()

    return pd.DataFrame(resultados).sort_values(by="Frequencia", ascending=False)


def exibir_analise_individual(nome: str):
    df_decadas, erro = buscar_frequencia_decadas(nome)
    if erro:
        st.error(erro)
        return

    total_nacional = int(df_decadas["frequencia"].sum())
    pico = df_decadas.loc[df_decadas["frequencia"].idxmax()]

    col1, col2, col3 = st.columns(3)
    col1.metric("Nome pesquisado", df_decadas["nome"].iloc[0])
    col2.metric("Total registrado no Brasil", f"{total_nacional:,}".replace(",", "."))
    col3.metric(
        "Decada de pico",
        f"{pico['periodo']} ({int(pico['frequencia']):,})".replace(",", "."),
    )

    fig_linha = px.line(
        df_decadas,
        x="periodo",
        y="frequencia",
        markers=True,
        title=f"Evolucao por decada - {df_decadas['nome'].iloc[0]}",
        labels={"periodo": "Periodo", "frequencia": "Registros"},
    )
    fig_linha.update_traces(line_width=3)
    st.plotly_chart(fig_linha, use_container_width=True)

    with st.spinner("Carregando distribuicao por estado..."):
        df_uf = buscar_frequencia_estados(nome)

    if not df_uf.empty:
        fig_bar = px.bar(
            df_uf.head(15),
            x="Estado",
            y="Frequencia",
            title=f"Top 15 estados com maior ocorrencia - {df_decadas['nome'].iloc[0]}",
            labels={"Estado": "Estado", "Frequencia": "Registros"},
        )
        st.plotly_chart(fig_bar, use_container_width=True)
    else:
        st.warning("Nao foi possivel carregar os dados estaduais no momento.")


def exibir_comparacao(nomes: list[str]):
    frames = []
    resumo = []

    for nome in nomes:
        df, erro = buscar_frequencia_decadas(nome)
        if erro:
            st.warning(f"{nome}: {erro}")
            continue
        frames.append(df)
        resumo.append(
            {
                "Nome": df["nome"].iloc[0],
                "Total Nacional": int(df["frequencia"].sum()),
            }
        )

    if len(frames) < 2:
        st.info("Informe pelo menos dois nomes validos para gerar a comparacao.")
        return

    df_comp = pd.concat(frames, ignore_index=True)
    df_resumo = pd.DataFrame(resumo).sort_values(by="Total Nacional", ascending=False)

    st.subheader("Total acumulado por nome")
    st.dataframe(df_resumo, use_container_width=True, hide_index=True)

    fig_comp = px.line(
        df_comp,
        x="periodo",
        y="frequencia",
        color="nome",
        markers=True,
        title="Comparativo de popularidade por decada",
        labels={"periodo": "Periodo", "frequencia": "Registros", "nome": "Nome"},
    )
    st.plotly_chart(fig_comp, use_container_width=True)


def main():
    st.title("Popularidade de Nomes no Brasil (IBGE)")
    st.caption("Consulta de registros historicos e distribuicao geografica via API do IBGE.")

    aba_consulta, aba_comparacao = st.tabs(["Consulta Individual", "Comparar Nomes"])

    with aba_consulta:
        with st.form("form_individual"):
            nome_input = st.text_input("Digite um nome proprio", value="Maria")
            enviado = st.form_submit_button("Pesquisar")

        if enviado or nome_input:
            exibir_analise_individual(nome_input)

    with aba_comparacao:
        with st.form("form_comparacao"):
            nomes_texto = st.text_input(
                "Digite dois ou mais nomes separados por virgula",
                value="Gabriel, Lucas, Enzo",
            )
            comparar = st.form_submit_button("Comparar")

        if comparar or nomes_texto:
            lista_nomes = [n.strip() for n in nomes_texto.split(",") if n.strip()]
            exibir_comparacao(lista_nomes)


if __name__ == "__main__":
    main()
