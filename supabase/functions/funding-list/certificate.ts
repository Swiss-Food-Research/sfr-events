// TWINT hands out the shop's certificate as a .p12 file with a password; a connection needs its parts as PEM text.
import forge from "npm:node-forge@1.3.3";

export function openCertificate(base64: string, password: string): { cert: string; key: string; until: Date } {
  const p12 = forge.pkcs12.pkcs12FromAsn1(forge.asn1.fromDer(forge.util.decode64(base64.replace(/\s+/g, ""))), password);
  const bags = (type: string) => p12.getBags({ bagType: type })[type] ?? [];
  const key = [...bags(forge.pki.oids.pkcs8ShroudedKeyBag), ...bags(forge.pki.oids.keyBag)][0]?.key;
  const certs = bags(forge.pki.oids.certBag).map((b: { cert?: unknown }) => b.cert).filter(Boolean);
  const own = certs.find((c: { publicKey: { n: { equals: (n: unknown) => boolean } } }) => c.publicKey.n.equals(key?.n));
  if (!key || !own) throw new Error("certificate without its key");
  const chain = [own, ...certs.filter((c: unknown) => c !== own)];
  return { cert: chain.map((c) => forge.pki.certificateToPem(c)).join("\n"), key: forge.pki.privateKeyToPem(key),
    until: own.validity.notAfter };
}
