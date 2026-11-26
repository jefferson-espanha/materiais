import os
import re
import psycopg2
from psycopg2.extras import RealDictCursor
from nicegui import app, ui

app.add_static_files('/static', '.')

PORT = int(os.getenv('PORT', '8080'))

DATABASE_URL = os.getenv(
    'DATABASE_URL',
    'postgresql://neondb_owner:npg_0hKgv8FNPuoC@ep-bold-frog-bc570g4q-pooler.c-16.us-east-1.aws.neon.tech/neondb?sslmode=require'
)

ANOS_EXERCICIO = ['2023', '2024', '2025', '2026', '2027']

CATEGORIAS_PADRAO = [
    'Expediente e Escritório',
    'Limpeza e Higiene',
    'Copa e Cozinha',
    'Informática e Suprimentos',
    'Manutenção Predial / Ferragens',
    'Outros Materiais de Consumo',
]


def get_db_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


def inicializar_banco():
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS gastos_material_consumo_exercicio (
                id SERIAL PRIMARY KEY,
                ano_exercicio VARCHAR(4) NOT NULL,
                categoria VARCHAR(120) NOT NULL,
                descricao TEXT NOT NULL,
                documento_ref VARCHAR(120) DEFAULT '',
                valor NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
                criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f'Erro ao inicializar o banco de dados: {e}')


def moeda_para_float(texto):
    if isinstance(texto, (int, float)):
        return float(texto)
    digitos = re.sub(r'\D', '', str(texto or ''))
    if not digitos:
        return 0.0
    return int(digitos) / 100.0


def float_para_moeda(valor_float):
    val = float(valor_float or 0.0)
    return f'R$ {val:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def formatar_moeda_calculadora(valor_str):
    return float_para_moeda(moeda_para_float(valor_str))


def calcular_variacao_pct(atual: float, anterior: float):
    diff = atual - anterior
    if anterior == 0.0:
        if atual == 0.0:
            return 0.0, 0.0
        return diff, None
    pct = ((atual - anterior) / abs(anterior)) * 100.0
    return diff, pct


def formatar_variacao_texto(atual: float, anterior: float, ano_anterior: str):
    diff, pct = calcular_variacao_pct(atual, anterior)
    sinal_diff = '+' if diff > 0 else ''
    diff_txt = f'{sinal_diff}{float_para_moeda(diff)}'
    if pct is None:
        return f'Novo gasto vs exercício {ano_anterior} ({diff_txt})'
    if pct > 0:
        return f'▲ Aumento de {pct:.1f}% vs {ano_anterior} ({diff_txt})'
    if pct < 0:
        return f'▼ Redução de {abs(pct):.1f}% vs {ano_anterior} ({diff_txt})'
    return f'= Estável (0,0%) vs {ano_anterior}'


inicializar_banco()


@ui.page('/')
def material_consumo_exercicio_page():
    ui.colors(primary='#1e3a8a')

    # Cabeçalho
    with ui.header().classes('bg-blue-950 text-white p-4 flex justify-between items-center shadow-lg'):
        with ui.row().classes('items-center gap-3'):
            ui.icon('inventory_2', size='32px').classes('text-blue-300')
            ui.label('Procuradoria do Município').classes('text-2xl font-bold tracking-wide')

        ui.button(
            'Voltar ao Portal',
            on_click=lambda: ui.open('https://portal-sistemas-procuradoria.onrender.com')
        ).classes('bg-blue-800 text-white text-sm')

    with ui.column().classes('w-full p-6 max-w-7xl mx-auto items-center gap-4'):

        # Título e Filtro por Exercício
        with ui.column().classes('text-center my-1 w-full items-center'):
            ui.label('Histórico de Gastos com Material de Consumo').classes(
                'text-3xl font-extrabold text-gray-800 mb-1'
            )
            ui.label(
                'Controle por exercício, variação percentual de aumento/redução e dashboard'
            ).classes('text-sm text-gray-600 mb-2')

            with ui.row().classes('items-center gap-4 my-2 flex-wrap justify-center'):
                ui.label('Exercício:').classes('text-base font-bold text-gray-700')
                select_ano = ui.select(
                    options=ANOS_EXERCICIO,
                    value='2026',
                    on_change=lambda _: recarregar_tudo()
                ).classes('w-32').props('outlined dense bg-color=white')

                filtro_categoria = ui.select(
                    options=['Todas as Categorias'] + CATEGORIAS_PADRAO,
                    value='Todas as Categorias',
                    label='Categoria',
                    on_change=lambda _: atualizar_dashboard_e_tabela()
                ).classes('w-64').props('outlined dense bg-color=white')

        # Cards de KPIs e Variação Percentual entre Exercícios
        with ui.grid().classes('w-full grid-cols-1 md:grid-cols-3 gap-4'):
            with ui.card().classes('p-5 rounded-xl shadow-md border border-blue-100 bg-white'):
                ui.label('Total no Exercício Selecionado').classes('text-xs font-bold uppercase text-gray-500')
                kpi_ano_valor = ui.label('R$ 0,00').classes('text-2xl font-extrabold text-blue-950 my-1')
                kpi_variacao_ano = ui.label('Sem base do exercício anterior').classes('text-sm font-semibold text-gray-600')

            with ui.card().classes('p-5 rounded-xl shadow-md border border-emerald-100 bg-white'):
                ui.label('Total Exercício Anterior').classes('text-xs font-bold uppercase text-gray-500')
                kpi_ano_ant_valor = ui.label('R$ 0,00').classes('text-2xl font-extrabold text-emerald-800 my-1')
                kpi_ano_ant_sub = ui.label('Base de comparação').classes('text-sm font-semibold text-gray-600')

            with ui.card().classes('p-5 rounded-xl shadow-md border border-amber-100 bg-white'):
                ui.label('Quantidade de Lançamentos').classes('text-xs font-bold uppercase text-gray-500')
                kpi_qtd_lanc = ui.label('0').classes('text-2xl font-extrabold text-amber-700 my-1')
                kpi_maior_cat = ui.label('Maior categoria: -').classes('text-sm font-semibold text-gray-600')

        # Dashboard de Gráficos
        with ui.grid().classes('w-full grid-cols-1 lg:grid-cols-2 gap-6 my-2'):
            with ui.card().classes('p-5 rounded-xl shadow-md border border-gray-200 bg-white'):
                ui.label('Gastos por Exercício (R$)').classes('text-base font-bold text-gray-800 mb-2')
                grafico_exercicios = ui.echart({
                    'tooltip': {'trigger': 'axis'},
                    'grid': {'left': '12%', 'right': '5%', 'bottom': '12%', 'top': '12%'},
                    'xAxis': {
                        'type': 'category',
                        'data': ANOS_EXERCICIO,
                    },
                    'yAxis': {'type': 'value'},
                    'series': [{
                        'name': 'Gasto (R$)',
                        'type': 'bar',
                        'data': [0.0] * len(ANOS_EXERCICIO),
                        'itemStyle': {'color': '#1e3a8a', 'borderRadius': [6, 6, 0, 0]},
                    }],
                }).classes('w-full h-72')

            with ui.card().classes('p-5 rounded-xl shadow-md border border-gray-200 bg-white'):
                ui.label('Gastos por Categoria no Exercício').classes('text-base font-bold text-gray-800 mb-2')
                grafico_categorias = ui.echart({
                    'tooltip': {'trigger': 'item', 'formatter': '{b}: R$ {c} ({d}%)'},
                    'legend': {'bottom': '0%'},
                    'series': [{
                        'name': 'Categoria',
                        'type': 'pie',
                        'radius': ['40%', '68%'],
                        'center': ['50%', '45%'],
                        'data': [],
                    }],
                }).classes('w-full h-72')

        # Formulário de Lançamento por Exercício
        with ui.card().classes('w-full p-6 shadow-md rounded-xl border border-gray-200 bg-white my-2'):
            ui.label('Registrar Gasto com Material de Consumo').classes('text-lg font-bold text-gray-800 mb-2')

            with ui.column().classes('w-full gap-4'):
                with ui.row().classes('w-full gap-4 flex-col sm:flex-row'):
                    cad_categoria = ui.select(
                        label='Categoria do Material:',
                        options=CATEGORIAS_PADRAO,
                        value=CATEGORIAS_PADRAO[0]
                    ).classes('w-full sm:w-1/3').props('outlined dense')

                    cad_doc = ui.input(
                        label='Processo SEI / Nota / Empenho:',
                        placeholder='Ex: SEI 6010.2026/0010 • NE 120'
                    ).classes('w-full sm:w-1/3').props('outlined dense')

                    cad_valor = ui.input(
                        label='Valor do Gasto:',
                        value='R$ 0,00'
                    ).classes('w-full sm:w-1/3').props('outlined dense')

                cad_descricao = ui.textarea(
                    label='Descrição dos materiais de consumo:',
                    placeholder='Ex: Resmas de papel A4, canetas, álcool 70%, detergente, café...'
                ).classes('w-full').props('outlined dense autogrow rows=1')

                cad_valor.on(
                    'update:model-value',
                    lambda e: setattr(cad_valor, 'value', formatar_moeda_calculadora(e.args))
                )

                def salvar_gasto():
                    ano_str = select_ano.value
                    val_float = moeda_para_float(cad_valor.value)

                    if not cad_descricao.value.strip():
                        ui.notify('Informe a descrição do material de consumo!', type='warning')
                        return
                    if val_float <= 0:
                        ui.notify('Informe um valor maior que R$ 0,00!', type='warning')
                        return

                    try:
                        conn = get_db_connection()
                        cur = conn.cursor()
                        cur.execute("""
                            INSERT INTO gastos_material_consumo_exercicio
                            (ano_exercicio, categoria, descricao, documento_ref, valor)
                            VALUES (%s, %s, %s, %s, %s);
                        """, (
                            ano_str,
                            cad_categoria.value,
                            cad_descricao.value.strip(),
                            (cad_doc.value or '').strip(),
                            val_float,
                        ))
                        conn.commit()
                        cur.close()
                        conn.close()

                        cad_descricao.value = ''
                        cad_doc.value = ''
                        cad_valor.value = 'R$ 0,00'
                        recarregar_tudo()
                        ui.notify(f'Gasto salvo no exercício {ano_str}!', type='positive')
                    except Exception as err:
                        ui.notify(f'Erro ao salvar gasto: {err}', type='negative')

                with ui.row().classes('w-full justify-end mt-1'):
                    ui.button(
                        'Salvar Gasto',
                        icon='add',
                        on_click=salvar_gasto
                    ).classes('bg-blue-900 text-white font-bold py-2 px-6 rounded-lg shadow-md')

        # Tabela de Lançamentos do Exercício
        with ui.column().classes('w-full mt-2'):
            ui.label(
                'Lançamentos do Exercício (Duplo clique para Alterar / Excluir)'
            ).classes('text-lg font-bold text-gray-800 mb-2')

            colunas = [
                {'name': 'categoria', 'label': 'Categoria', 'field': 'categoria', 'align': 'left', 'sortable': True},
                {'name': 'descricao', 'label': 'Descrição / Materiais', 'field': 'descricao', 'align': 'left'},
                {'name': 'documento_ref', 'label': 'Processo / Nota / Empenho', 'field': 'documento_ref', 'align': 'left'},
                {'name': 'valor_txt', 'label': 'Valor', 'field': 'valor_txt', 'align': 'right', 'sortable': True},
            ]

            tabela = ui.table(
                columns=colunas,
                rows=[],
                row_key='id'
            ).classes('w-full shadow-md rounded-xl border border-gray-100 bg-white cursor-pointer')

        # Modal de Edição / Exclusão
        with ui.dialog() as modal_edicao, ui.card().classes('w-full max-w-lg p-6'):
            ui.label('Editar / Excluir Gasto').classes('text-xl font-bold mb-4 text-gray-800')

            edit_id = ui.input('ID').classes('hidden')
            edit_categoria = ui.select('Categoria', options=CATEGORIAS_PADRAO).classes('w-full').props('outlined dense')
            edit_doc = ui.input('Processo / Nota / Empenho').classes('w-full').props('outlined dense')
            edit_descricao = ui.textarea('Descrição').classes('w-full').props('outlined dense autogrow rows=1')
            edit_valor = ui.input('Valor').classes('w-full').props('outlined dense')

            edit_valor.on(
                'update:model-value',
                lambda e: setattr(edit_valor, 'value', formatar_moeda_calculadora(e.args))
            )

            def salvar_edicao():
                try:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute("""
                        UPDATE gastos_material_consumo_exercicio
                        SET categoria = %s,
                            documento_ref = %s,
                            descricao = %s,
                            valor = %s
                        WHERE id = %s;
                    """, (
                        edit_categoria.value,
                        (edit_doc.value or '').strip(),
                        edit_descricao.value.strip(),
                        moeda_para_float(edit_valor.value),
                        int(edit_id.value),
                    ))
                    conn.commit()
                    cur.close()
                    conn.close()

                    modal_edicao.close()
                    recarregar_tudo()
                    ui.notify('Gasto atualizado!', type='positive')
                except Exception as err:
                    ui.notify(f'Erro ao atualizar gasto: {err}', type='negative')

            def excluir_gasto():
                try:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute('DELETE FROM gastos_material_consumo_exercicio WHERE id = %s;', (int(edit_id.value),))
                    conn.commit()
                    cur.close()
                    conn.close()

                    modal_edicao.close()
                    recarregar_tudo()
                    ui.notify('Gasto excluído!', type='negative')
                except Exception as err:
                    ui.notify(f'Erro ao excluir gasto: {err}', type='negative')

            with ui.row().classes('w-full justify-between mt-4'):
                ui.button('Excluir', color='red', on_click=excluir_gasto).classes('text-white')
                with ui.row().classes('gap-2'):
                    ui.button('Cancelar', on_click=modal_edicao.close).props('flat')
                    ui.button('Salvar Alterações', color='primary', on_click=salvar_edicao)

        def abrir_edicao(item):
            edit_id.value = str(item['id'])
            edit_categoria.value = item['categoria'] if item['categoria'] in CATEGORIAS_PADRAO else CATEGORIAS_PADRAO[-1]
            edit_doc.value = item.get('documento_ref', '')
            edit_descricao.value = item['descricao']
            edit_valor.value = float_para_moeda(item['valor'])
            modal_edicao.open()

        tabela.on('row-dblclick', lambda e: abrir_edicao(e.args[1]))

        registros_ano_atual: list[dict] = []
        totais_por_ano: dict[str, float] = {a: 0.0 for a in ANOS_EXERCICIO}

        def recarregar_tudo():
            nonlocal registros_ano_atual, totais_por_ano
            ano_str = select_ano.value
            try:
                conn = get_db_connection()
                cur = conn.cursor()

                cur.execute("""
                    SELECT id, ano_exercicio, categoria, descricao, documento_ref, valor
                    FROM gastos_material_consumo_exercicio
                    WHERE ano_exercicio = %s
                    ORDER BY id ASC;
                """, (ano_str,))
                registros_ano_atual = cur.fetchall()

                cur.execute("""
                    SELECT ano_exercicio, COALESCE(SUM(valor), 0) AS total
                    FROM gastos_material_consumo_exercicio
                    GROUP BY ano_exercicio;
                """)
                rows_anos = cur.fetchall()
                totais_por_ano = {a: 0.0 for a in ANOS_EXERCICIO}
                for r in rows_anos:
                    totais_por_ano[str(r['ano_exercicio'])] = float(r['total'] or 0.0)

                cur.close()
                conn.close()
            except Exception as err:
                ui.notify(f'Erro ao buscar dados: {err}', type='negative')
                registros_ano_atual = []
                totais_por_ano = {a: 0.0 for a in ANOS_EXERCICIO}

            atualizar_dashboard_e_tabela()

        def atualizar_dashboard_e_tabela():
            ano_str = select_ano.value
            ano_anterior_str = str(int(ano_str) - 1)
            cat_filtro = filtro_categoria.value

            filtrados = [
                r for r in registros_ano_atual
                if cat_filtro == 'Todas as Categorias' or r['categoria'] == cat_filtro
            ]

            total_ano = sum(float(r['valor'] or 0.0) for r in filtrados)
            total_ano_ant = totais_por_ano.get(ano_anterior_str, 0.0)

            kpi_ano_valor.text = float_para_moeda(total_ano)
            kpi_variacao_ano.text = formatar_variacao_texto(total_ano, total_ano_ant, ano_anterior_str)

            kpi_ano_ant_valor.text = float_para_moeda(total_ano_ant)
            kpi_ano_ant_sub.text = f'Exercício {ano_anterior_str}'

            kpi_qtd_lanc.text = str(len(filtrados))

            por_cat: dict[str, float] = {}
            for r in filtrados:
                c_nome = r['categoria']
                por_cat[c_nome] = por_cat.get(c_nome, 0.0) + float(r['valor'] or 0.0)

            if por_cat:
                maior_c = max(por_cat, key=lambda k: por_cat[k])
                kpi_maior_cat.text = f'Maior categoria: {maior_c} ({float_para_moeda(por_cat[maior_c])})'
            else:
                kpi_maior_cat.text = 'Maior categoria: -'

            grafico_exercicios.options['series'][0]['data'] = [
                round(totais_por_ano.get(a, 0.0), 2) for a in ANOS_EXERCICIO
            ]
            grafico_exercicios.update()

            grafico_categorias.options['series'][0]['data'] = [
                {'name': k, 'value': round(v, 2)} for k, v in por_cat.items() if v > 0
            ]
            grafico_categorias.update()

            rows = [
                {
                    'id': r['id'],
                    'categoria': r['categoria'],
                    'descricao': r['descricao'],
                    'documento_ref': r.get('documento_ref') or '-',
                    'valor': float(r['valor'] or 0.0),
                    'valor_txt': float_para_moeda(r['valor']),
                }
                for r in filtrados
            ]
            tabela.rows = rows
            tabela.update()

        recarregar_tudo()

    with ui.footer().classes('bg-gray-100 text-gray-600 p-4 text-center text-sm border-t mt-12'):
        ui.label('Prefeitura Municipal de Francisco Morato — Procuradoria do Município © 2026')


if __name__ in {'__main__', '__mp_main__'}:
    ui.run(host='0.0.0.0', port=PORT, reload=False)
