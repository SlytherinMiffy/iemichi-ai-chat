import {AnimationMixer} from 'three'

// delta, cue and transition times are in seconds. State names match the GLB clips.
export class Conversation {
  constructor({scene,animations},initial='idle') {
    this.mixer=new AnimationMixer(scene)
    this.actions=new Map()
    this.curves=new Map()
    for(const name of ['idle','listening','thinking','speaking','greeting','bow','agree','disagree','laugh','surprised','present','question']){
      const clip=animations.find(c=>c.name===name)
      if(!clip) throw Error('Missing '+name)
      this.actions.set(name,this.mixer.clipAction(clip))
    }
    this.mouth=scene.getObjectByName('Lips')
    this.override=null
    this.setState(initial,0)
    this.update(0)
  }
  setState(name,seconds) {
    if(seconds==null)seconds=['greeting','present','speaking','question','bow'].includes(this.state)?.68:.38
    if(!this.actions.has(name))throw Error('Unknown state '+name)
    if(this.state===name && seconds>0)return
    this.curves.clear()
    for(const [key,a] of this.actions){
      const weight=a.isRunning()?a.getEffectiveWeight():0
      if(key===name && (!a.isRunning() || seconds===0))a.reset().play().setEffectiveWeight(weight)
      this.curves.set(key,weight)
      if(seconds===0){if(key===name)a.setEffectiveWeight(1);else a.stop().setEffectiveWeight(0)}
    }
    this.state=name
    this.age=0
    this.fade=seconds
  }
  // Null returns to the silent demo. Zero closes the jaw for a real pause.
  setMouthOpen(v){this.setViseme('aa',v)}
  setViseme(vowel,amount){
    if(amount==null){this.override=null;return}
    const key={aa:'mouth_open',ih:'ih',ou:'ou',ee:'ee',oh:'oh',neutral:''}[vowel]
    if(key===undefined)throw Error('Unknown viseme')
    this.override={key,value:Math.max(0,Math.min(1,Number(amount)||0))}
  }
  update(dt){
    this.age+=dt
    if(this.fade>0){
      const t=Math.min(1,this.age/this.fade),f=t*t*(3-2*t)
      for(const [n,a] of this.actions){
        const w=(this.curves.get(n)||0)*(1-f)+(n===this.state?f:0)
        if(t===1 && n!==this.state)a.stop()
        a.setEffectiveWeight(w)
      }
      if(t===1)this.fade=0
    }
    // Restore the sampled values before the mixer tests for unchanged channels.
    // Otherwise a last live vowel could remain open on a silent clip.
    if(this.restoreMouth){
      this.mouth.morphTargetInfluences.splice(0,this.restoreMouth.length,...this.restoreMouth)
      this.restoreMouth=null
    }
    this.mixer.update(dt)
    if(this.override){
      this.restoreMouth=this.mouth.morphTargetInfluences.slice()
      const {key,value}=this.override
      for(const n of ['mouth_open','ih','ou','ee','oh']){
        this.mouth.morphTargetInfluences[this.mouth.morphTargetDictionary[n]]=key===n?value:0
      }
    }
  }
  seek(name,time){
    this.setState(name,0)
    this.actions.get(name).time=Math.min(Math.max(0,time),this.duration-.000001)
    this.update(0)
  }
  get duration(){return this.actions.get(this.state).getClip().duration}
  get time(){return this.actions.get(this.state).time}
  dispose(){this.mixer.stopAllAction();this.mixer.uncacheRoot(this.mixer.getRoot())}
}
