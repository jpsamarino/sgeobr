"""Testes Unitários Puros: Passo 08 - Agrupamento Espacial e Unificação de street_id.

Testa isoladamente em memória os algoritmos de Union-Find, limiares de distância por tipo
de logradouro, remoção de prefixos e agrupamento espacial (`build_clusters`).
"""

import importlib

p08 = importlib.import_module("pipelines.08_migrate_street_id")
make_union_find = p08.make_union_find
find = p08.find
union = p08.union
are_close = p08.are_close
get_threshold = p08.get_threshold
strip_prefix = p08.strip_prefix
build_clusters = p08.build_clusters
merge_prefix_conflicts = p08.merge_prefix_conflicts
AddressInfo = p08.AddressInfo
ClusterState = p08.ClusterState


def test_union_find_basic_operations():
    """Valida o funcionamento correto do algoritmo Union-Find (Disjoint Set)."""
    ids = [1, 2, 3, 4, 5]
    parent, rank = make_union_find(ids)

    # Inicialmente, cada nó é seu próprio representante
    for i in ids:
        assert find(parent, i) == i

    # Unifica 1 e 2
    union(parent, rank, 1, 2)
    assert find(parent, 1) == find(parent, 2)
    assert find(parent, 1) != find(parent, 3)

    # Unifica 3 e 4
    union(parent, rank, 3, 4)
    assert find(parent, 3) == find(parent, 4)

    # Unifica os dois conjuntos ligando 2 e 3 -> todos {1, 2, 3, 4} viram o mesmo conjunto
    union(parent, rank, 2, 3)
    assert find(parent, 1) == find(parent, 4)
    assert find(parent, 5) != find(parent, 1)


def test_are_close_haversine_distance():
    """Valida a detecção de proximidade espacial entre nuvens de pontos."""
    # Pontos separados por ~20 metros
    pts_close_1 = [(-19.9320, -43.9380)]
    pts_close_2 = [(-19.9321, -43.9381)]
    assert are_close(pts_close_1, pts_close_2, threshold=50) is True

    # Pontos separados por ~2 km
    pts_far = [(-19.9500, -43.9500)]
    assert are_close(pts_close_1, pts_far, threshold=100) is False

    # Lista vazia não deve quebrar
    assert are_close([], pts_close_1, threshold=100) is False


def test_get_threshold_by_street_type():
    """Valida os limiares métricos específicos para cada categoria de logradouro."""
    assert get_threshold("AVENIDA AFONSO PENA") == 1500
    assert get_threshold("AV PAULISTA") == 1500
    assert get_threshold("AV. PAULISTA") == 1500
    assert get_threshold("RODOVIA BR 101") == 5000
    assert get_threshold("ROD ANCHIETA") == 5000
    assert get_threshold("SP 330") == 5000
    assert get_threshold("ESTRADA VELHA") == 3000
    assert get_threshold("EST DO COELHO") == 3000
    assert get_threshold("VIA ANCHIETA") == 3000
    assert get_threshold("VIADUTO SANTA IFIGENIA") == 500
    assert get_threshold("TRAVESSA DAS FLORES") == 100
    assert get_threshold("RUA SAO PAULO") == 600

    # Garante que abreviações com espaço não causem falsos positivos em palavras compostas
    assert get_threshold("AVELINO GOMES") == 600  # "AV" não deve casar "AVELINO"
    assert get_threshold("RUA RODRIGO SILVA") == 600  # "ROD " não deve casar "RODRIGO"
    assert get_threshold("RUA DO ESPORTE") == 600  # "SP " não deve casar "ESPORTE"
    assert (
        get_threshold("RUA DOS ESTUDANTES") == 600
    )  # "EST " não deve casar "ESTUDANTES"
    assert get_threshold("RUA DONA OCTAVIA") == 600  # "VIA " não deve casar "OCTAVIA"

    # Padrão para tipos não listados
    assert get_threshold("BECO DA ESPERANCA") == 600


def test_strip_prefix():
    """Valida a remoção de prefixos padronizados de vias."""
    assert strip_prefix("RUA DAS FLORES") == "DAS FLORES"
    assert strip_prefix("rua das flores") == "das flores"
    assert strip_prefix("AVENIDA BRASIL") == "BRASIL"
    assert strip_prefix("RODOVIA FERNÃO DIAS") == "FERNÃO DIAS"
    assert strip_prefix("ESTRADA DO COELHO") == "DO COELHO"
    # Tipos que não são prefixos removíveis devem ser mantidos intactos
    assert strip_prefix("ALAMEDA DAS ROSAS") == "ALAMEDA DAS ROSAS"
    assert strip_prefix("PRACA DA SE") == "PRACA DA SE"


def test_build_clusters_spatial_clustering():
    """Valida agrupamento espacial de vias homônimas (mesmo nome na mesma cidade)."""
    state = ClusterState()
    city = 3106200
    street = "RUA SAO PEDRO"

    # ID 1 e ID 2 estão próximos (~30 metros) -> devem cair no mesmo cluster
    state.address_info[1] = AddressInfo(
        street=street, city=city, lat=-19.9320, lon=-43.9380, is_original=True
    )
    state.address_points[1] = [(-19.9320, -43.9380)]

    state.address_info[2] = AddressInfo(
        street=street, city=city, lat=-19.9322, lon=-43.9381, is_original=True
    )
    state.address_points[2] = [(-19.9322, -43.9381)]

    # ID 3 tem o mesmo nome, mas está a 15 km de distância -> deve virar outro cluster!
    state.address_info[3] = AddressInfo(
        street=street, city=city, lat=-19.8000, lon=-43.8000, is_original=True
    )
    state.address_points[3] = [(-19.8000, -43.8000)]

    state.groups[(city, street)] = [1, 2, 3]

    clusters = build_clusters(state)

    # 1 e 2 unificados
    assert clusters[1] == clusters[2]
    # 3 separado
    assert clusters[3] != clusters[1]


def test_merge_prefix_conflicts():
    """Valida unificação de clusters contíguos onde um é 'RUA' e o outro 'AVENIDA' do mesmo radical."""
    state = ClusterState()
    city = 3106200

    # Cluster 1: RUA BRASIL (nº 1)
    state.address_info[1] = AddressInfo(
        street="RUA BRASIL", city=city, lat=-19.9320, lon=-43.9380, is_original=True
    )
    state.address_points[1] = [(-19.9320, -43.9380)]

    # Cluster 2: AVENIDA BRASIL (nº 2), a 50 metros
    state.address_info[2] = AddressInfo(
        street="AVENIDA BRASIL", city=city, lat=-19.9324, lon=-43.9380, is_original=True
    )
    state.address_points[2] = [(-19.9324, -43.9380)]

    # Clusters iniciais separados (ID 1 -> 1, ID 2 -> 2)
    initial_clusters = {1: 1, 2: 2}

    merged = merge_prefix_conflicts(state, initial_clusters, threshold=200)

    # Devem ter sido unificados sob o mesmo cluster_id
    assert merged[1] == merged[2]
