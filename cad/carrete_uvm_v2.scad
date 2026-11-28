// Carrete UVM v2 - Ajustado al reglamento (3-5 cm diam x 3-5 cm alto, 20-40 g)
// Forma tipo reloj de arena con transicion a 45 grados (impresion 100% sin soportes)

d_ext     = 50.0;   // Diametro exterior (max reglamento 50 mm)
d_cintura = 28.0;   // Diametro cintura central (agarre garra)
h_total   = 50.0;   // Altura total (max reglamento 50 mm)
h_borde   = 7.0;    // Espesor del borde cilindrico inferior/superior
chaflan   = 0.8;    // Chaflan exterior inferior/superior
$fn       = 128;

h_trans   = (d_ext - d_cintura) / 2;              // 11.0 mm -> angulo 45 deg
h_cintura = h_total - 2 * (h_borde + h_trans);    // 14.0 mm

rotate_extrude()
    polygon(points=[
        [0, 0],
        [d_ext/2 - chaflan, 0],
        [d_ext/2, chaflan],
        [d_ext/2, h_borde],
        [d_cintura/2, h_borde + h_trans],
        [d_cintura/2, h_borde + h_trans + h_cintura],
        [d_ext/2, h_total - h_borde],
        [d_ext/2, h_total - chaflan],
        [d_ext/2 - chaflan, h_total],
        [0, h_total]
    ]);
