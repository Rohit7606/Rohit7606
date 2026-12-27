// Cumulative contribution graph in the existing monitor coordinates.
const series = (count, fn) => Array.from({length: count}, (_, i) => fn(i)).join("");

function annualPanel(data, panel, colors) {
  const [x, y, w, h] = panel.bounds;
  const n = data.values;
  const ink = colors.foreground ?? "#f4f8ff", lime = colors.chart ?? "#9cef70";
  const text = (a,b,value,size,fill=ink,weight=500) =>
    `<text x="${a}" y="${b}" font-family="Arial,sans-serif" font-size="${size}" font-weight="${weight}" fill="${fill}">${value}</text>`;
  const rect = (a,b,width,height,fill) =>
    `<rect x="${a}" y="${b}" width="${width}" height="${height}" fill="${fill}"/>`;
  const total = String(data.total);
  const headline = total+" contributions";
  const top = 25, height = h-top-4;
  let title = text(3,16,headline,Math.min(16, (w-6)/(headline.length*.54)));
  let body = "";

    // Bucket endpoints preserve all 365 daily increments, including the last.
    const steps=50, dx=3, floor=h-4;
    let sum=0, idx=0, edge=`M3 ${floor}`;
    for(let i=0;i<steps;i++){
      const stop=Math.floor((i+1)*n.length/steps);
      while(idx<stop) sum+=n[idx++];
      const rise=2*Math.round((height-3)*sum/(2*Math.max(1,data.total)));
      edge+=`V${floor-rise}h${dx}`;
      if(rise>0) body+=rect(3+i*dx,floor-rise,dx,rise,"url(#tide)");
    }
    body=`<linearGradient id="tide" x2="0%" y2="100%"><stop stop-color="#40ce73"/><stop offset="1" stop-color="#0b4e3e"/></linearGradient>`+
      series(4,i=>rect(3,floor-21*i,150,1,"#334150"))+body+
      '<g opacity=".24">'+series(10,i=>rect(3,floor-9*i,150,1,"#122231"))+"</g>"+
      `<path d="${edge}" fill="none" stroke="${lime}" stroke-width="3"/>`;
  return `<g transform="translate(${x} ${y})">${title}<g shape-rendering="crispEdges">${body}</g></g>`;
}


import fs from 'node:fs';
const {reading, panels} = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(panels.map(bounds => annualPanel(reading, {bounds}, {}))));
