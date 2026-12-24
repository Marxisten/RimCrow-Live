export function placeholderDelta(source, target) {
  const tokens=value=>new Set(String(value??'').match(/\{[A-Za-z_][\w.-]*\}/g)||[])
  const a=tokens(source), b=tokens(target)
  return {missing:[...a].filter(x=>!b.has(x)),extra:[...b].filter(x=>!a.has(x))}
}

export function validateBatch(entries,source,validate) {
  const accepted=[],errors=[]
  for(const {key,text} of entries){
    const error=validate(key,text)
    if(error) errors.push({key,text,error,...placeholderDelta(source[key],text)})
    else accepted.push({key,text})
  }
  return {accepted,errors}
}
