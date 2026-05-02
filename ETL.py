import pandas as pd
from sqlalchemy import create_engine, text

# --- CONFIGURACION DE CONEXION ---
DATABASE_URL = "postgresql://postgres:andree2611@localhost:5432/Prac6"
engine = create_engine(DATABASE_URL, client_encoding='ISO-8859-1')

def ejecutar_etl():
    
    print("Iniciando Extracción..")
    # --- EXTRACCIÓN ---
    enc = 'ISO-8859-1'
    cols_web = ["ID", "INV", "PCODE", "DATE", "CATALOG", "QTY", "custnum"]
    
    df_web = pd.read_csv('Web_orders.txt', sep=';', skiprows=1, names=cols_web, quotechar='"', encoding=enc)
    df_catalog = pd.read_csv('Catalog_Orders.txt', encoding=enc)
    df_products = pd.read_csv('products.txt', encoding=enc)
    
    print("Extraccion completada.")

    # --- TRANSFORMACIÓN ---
    
    print("Iniciando Transformación..")
    def limpiar_datos(df):
        cols_texto = df.select_dtypes(include=['object', 'string']).columns
        for col in cols_texto:
            df[col] = df[col].astype(str).str.strip()
        return df

    # Limpieza de espacios y tipos
    df_web = limpiar_datos(df_web)
    df_catalog = limpiar_datos(df_catalog)
    df_products = limpiar_datos(df_products)

    # Normalizacion de categorias
    df_web['CATALOG'] = df_web['CATALOG'].replace({'Pet': 'Pets', 'Tosy': 'Toys', 'Sport': 'Sports', 'Gardenings': 'Gardening', 'Garden': 'Gardening'})
    df_web['SUCURSAL'] = 'Web'
    
    # Formateo de fechas
    df_web['DATE'] = pd.to_datetime(df_web['DATE'], dayfirst=True, errors='coerce')
    df_catalog['DATE'] = pd.to_datetime(df_catalog['DATE'], format='%m/%y/%d %H:%M:%S', errors='coerce')
    df_catalog['SUCURSAL'] = 'Catalog'
    
    # Integracion y limpieza de nulos numericos
    df_ventas = pd.concat([df_web, df_catalog], ignore_index=True)
    df_ventas['QTY'] = pd.to_numeric(df_ventas['QTY'], errors='coerce').fillna(0)
    df_ventas['INV'] = pd.to_numeric(df_ventas['INV'], errors='coerce').fillna(0)
         
    # Crear Dim_Tiempo unica
    df_tiempo = pd.DataFrame()
    df_tiempo['fecha_completa'] = pd.concat([df_web['DATE'], df_catalog['DATE']]).unique()
    df_tiempo = df_tiempo.dropna()
    df_tiempo['fecha_completa'] = pd.to_datetime(df_tiempo['fecha_completa'])
    df_tiempo['dia'] = df_tiempo['fecha_completa'].dt.day
    df_tiempo['mes'] = df_tiempo['fecha_completa'].dt.month
    df_tiempo['anio'] = df_tiempo['fecha_completa'].dt.year

    print("Transformación completada.")

    # --- CARGA ---
    try:
        with engine.begin() as connection:
            print("Cargando dimensiones...")
            connection.execute(text("TRUNCATE TABLE hechos_ventas, dim_tiempo, dim_producto, dim_sucursal CASCADE;"))
            
            # Cargar Dim_Producto
            df_prod_sql = df_products.rename(columns={
                'PCODE': 'pcode', 'DESCRIP': 'descripcion', 'TYPE': 'tipo_producto', 
                'PRICE': 'precio_unitario', 'COST': 'costo_unitario', 'supplier': 'proveedor'
            })[['pcode', 'descripcion', 'tipo_producto', 'precio_unitario', 'costo_unitario', 'proveedor']]
            df_prod_sql.to_sql('dim_producto', connection, if_exists='append', index=False)

            # Cargar Dim_Tiempo
            df_tiempo.to_sql('dim_tiempo', connection, if_exists='append', index=False)
            
            # Cargar Dim_Sucursal
            pd.DataFrame({'nombre_sucursal': ['Web', 'Catalog']}).to_sql('dim_sucursal', connection, if_exists='append', index=False)

            # --- CARGA DE TABLA DE HECHOS (FINAL - CORREGIDO) ---
            print("Cargando Tabla de Hechos...")
            
            # Recuperamos IDs generados
            res_prod = pd.read_sql("SELECT producto_key, pcode FROM dim_producto", connection)
            res_tiempo = pd.read_sql("SELECT tiempo_key, fecha_completa FROM dim_tiempo", connection)
            res_suc = pd.read_sql("SELECT sucursal_key, nombre_sucursal FROM dim_sucursal", connection)

            # Uniones
            df_ventas['DATE'] = pd.to_datetime(df_ventas['DATE'])
            df_hechos = pd.merge(df_ventas, res_prod, left_on='PCODE', right_on='pcode')
            df_hechos = pd.merge(df_hechos, res_tiempo, left_on='DATE', right_on='fecha_completa')
            df_hechos = pd.merge(df_hechos, res_suc, left_on='SUCURSAL', right_on='nombre_sucursal')

            # Calculo de ingreso y REASIGNACION DE ID UNICO
            df_hechos = pd.merge(df_hechos, df_prod_sql[['pcode', 'precio_unitario']], on='pcode')
            df_hechos['ingreso_total'] = df_hechos['QTY'] * df_hechos['precio_unitario']
            df_hechos['transaccion_id_unico'] = range(1, len(df_hechos) + 1)
            df_hechos_final = df_hechos.rename(columns={'QTY': 'cantidad'})
            
            # Usamos transaccion_id_unico
            columnas_finales = ['transaccion_id_unico', 'producto_key', 'tiempo_key', 'sucursal_key', 'cantidad', 'ingreso_total']
            
            # Mapeo final a la tabla hechos_ventas
            df_to_db = df_hechos_final[columnas_finales].copy()
            df_to_db.columns = ['transaccion_id', 'producto_key', 'tiempo_key', 'sucursal_key', 'cantidad', 'ingreso_total']
            
            df_to_db.to_sql('hechos_ventas', connection, if_exists='append', index=False)

        print("ETL completado con éxito.")
        
    except Exception as e:
        print(f"Error crítico en la carga: {e}")

if __name__ == "__main__":
    ejecutar_etl()

