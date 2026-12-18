import { describe, expect, it } from "vitest";

import {
  PISTA_FORAL,
  avisoPrecision,
  describirTransformacion,
  enlaceSedeCatastro,
  formatoHa,
  formatoNumero,
  formatoPct,
  mensajeCatastro,
  nombreSistema,
  partirMotivos,
  tamanoCifra,
} from "./textos";
import type { Capa, Finca } from "./tipos";

function capa(estado: Capa["estado"], extra: Partial<Capa> = {}): Capa {
  return {
    capa: "catastro",
    estado,
    motivo: null,
    detalle: null,
    consultada_en: null,
    num_parcelas: 0,
    ...extra,
  };
}

function finca(c: Capa, suma: number | null = null): Pick<Finca, "capas" | "suma_pct_finca"> {
  return { capas: [c], suma_pct_finca: suma };
}

describe("formato", () => {
  it("reduce las cifras largas para que quepan en su recuadro", () => {
    expect(tamanoCifra(formatoNumero(13.6001, 4))).toBeUndefined();
    expect(tamanoCifra(formatoNumero(194.4105, 4))).toBe("cifra-media");
    expect(tamanoCifra(formatoNumero(9999.9999, 4))).toBe("cifra-media");
    expect(tamanoCifra(formatoNumero(12345.6789, 4))).toBe("cifra-larga");
    expect(tamanoCifra(formatoNumero(18952208.6353, 4))).toBe("cifra-enorme");
  });

  it("usa coma decimal y punto de miles", () => {
    expect(formatoHa(13.6001)).toBe("13,6001 ha");
    expect(formatoHa(194.41053, 2)).toBe("194,41 ha");
    expect(formatoPct(20.3318)).toBe("20,33 %");
    expect(formatoHa(12345.6, 1)).toBe("12.345,6 ha");
  });
});

describe("mensajeCatastro", () => {
  it("ok con una o varias parcelas", () => {
    expect(mensajeCatastro(finca(capa("ok", { num_parcelas: 14 }), 100))).toEqual({
      tono: "bien",
      titulo: "Ocupa 14 parcelas del Catastro",
      texto: null,
    });
    expect(mensajeCatastro(finca(capa("ok", { num_parcelas: 1 }), 100)).titulo).toBe(
      "Ocupa 1 parcela del Catastro",
    );
  });

  it("avisa si las parcelas no cubren la finca o se solapan", () => {
    const corta = mensajeCatastro(finca(capa("ok", { num_parcelas: 3 }), 87.25));
    expect(corta.tono).toBe("aviso");
    expect(corta.texto).toContain("87,3 %");
    expect(mensajeCatastro(finca(capa("ok", { num_parcelas: 3 }), 104)).texto).toContain(
      "se solapan",
    );
  });

  it("explica el vacío y el fallo sin jerga", () => {
    const vacio = mensajeCatastro(
      finca(capa("vacio", { motivo: "El Catastro no tiene parcelas en esta zona." })),
    );
    expect(vacio.tono).toBe("aviso");
    expect(vacio.texto).toBe(`El Catastro no tiene parcelas en esta zona. ${PISTA_FORAL}`);

    const fallo = mensajeCatastro(
      finca(capa("fallida", { motivo: "El Catastro ha tardado demasiado en responder." })),
    );
    expect(fallo.tono).toBe("error");
    expect(fallo.texto).toContain("La finca está guardada");
  });

  it("pendiente", () => {
    expect(mensajeCatastro(finca(capa("pendiente"))).tono).toBe("pendiente");
  });
});

describe("partirMotivos", () => {
  it("separa los problemas numerados sin cortar por «(huso 30)»", () => {
    const texto =
      "La finca tiene 2 problemas: 1) No se indica el sistema. Indícalo, por ejemplo «EPSG:23030» " +
      "(ED50, huso 30) o «EPSG:25830» (ETRS89, huso 30). 2) La geometría no es válida: el límite " +
      "se cruza consigo mismo en el punto (578150, 4456150).";
    expect(partirMotivos(texto)).toEqual({
      intro: "La finca tiene 2 problemas:",
      motivos: [
        "No se indica el sistema. Indícalo, por ejemplo «EPSG:23030» (ED50, huso 30) o «EPSG:25830» (ETRS89, huso 30).",
        "La geometría no es válida: el límite se cruza consigo mismo en el punto (578150, 4456150).",
      ],
    });
  });

  it("deja igual un único motivo", () => {
    expect(partirMotivos("Ponle un nombre a la finca.")).toEqual({
      intro: null,
      motivos: ["Ponle un nombre a la finca."],
    });
  });
});

describe("transformación", () => {
  const base = { mejor_posible: true, no_disponible: null };

  it("describe la rejilla del IGN y la conversión exacta", () => {
    expect(
      describirTransformacion({
        ...base,
        descripcion: "Inverse of UTM zone 30N + ED50 to ETRS89 (12)",
        precision_m: 0.2,
      }),
    ).toBe("Convertida a ETRS89 con la rejilla oficial del IGN, con una exactitud de ±0,2 m.");
    expect(
      describirTransformacion({ ...base, descripcion: "Inverse of UTM zone 30N", precision_m: 0 }),
    ).toContain("exacta");
  });

  it("avisa solo cuando la exactitud es peor de 2 m", () => {
    expect(avisoPrecision({ ...base, descripcion: "x", precision_m: 1 })).toBeNull();
    expect(avisoPrecision({ ...base, descripcion: "x", precision_m: 45 })).toContain("45 m");
  });
});

describe("enlaces y nombres", () => {
  it("parte la referencia catastral en dos mitades", () => {
    expect(enlaceSedeCatastro("16255A50900041")).toBe(
      "https://www1.sedecatastro.gob.es/CYCBienInmueble/OVCListaBienes.aspx?rc1=16255A5&rc2=0900041",
    );
  });

  it("da nombre a los sistemas conocidos", () => {
    expect(nombreSistema("EPSG:23030")).toBe("ED50 / UTM huso 30 (EPSG:23030)");
    expect(nombreSistema("EPSG:2062")).toBe("EPSG:2062");
  });
});
