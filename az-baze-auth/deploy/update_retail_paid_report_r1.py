#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-p;vYjfL3w%A{RwaEamAc&Mb_LwrP&?Id$Bayl!J@$;KMS(<9!UzO70I0{<PVL>T)K+R!_f}H*no8v#Ot$Xk?&I#>s{8`^FWg^}b53^y4Un|G&wZFcqx<yf)92j}z1d2=$e+a5_Tpx%p>2)nzuhR!yfD-}?Sdr{3wKyFi<2qywS;;8P8@|d+AIiJdXr{su5D{kyc4nPDo!qT;gMalsRrMs2xH<UNx%|&91Yla%OGK?b{Is<Yb^{WDVt8?`NGzEv9?HpOD|(u<jq;S@TSbtICx*n5-&;v7G>Hp3NlNJ6Kx(Z;Wc8+XTHsm9!J4^5hs~8&2ARZi<fFGOT5_2EC?-)B}o)R`_$4Fp_jp!=G4nLnucDQYR%-VHD4GldzdB5X|_z5*%(I}{KuUIEc8>?IWcrEIn%9{J$08sl$n;H#|!>0UVSfH&Rwsl^Wc6_JSi2Qj-#XI@XJoy?fjkda2z!c5Bsm2+V#WPY*vH+j3b}Tw9a7A>l=~TNEqN0X|-$k^f`Xl-f9uA6YwcBB*H-5snfDs?ZZQ(7e~xmrp%@BJELUD%)FMYq$~50#`d1Rv4t(F!FYqr25JzAofA2(dwZw*E7f4$v6_RGF5|#=7pw3D%eYWC4lkLDtWbeJJ@*oKQHH;^nc5%VwAxv+44Lcsz6<>6-Bh~a7+S@M<oxDE@NnGk_C}q7!MVmPBUJ(aQFOxC^VcF#220gGJ~kFIFJ+$qPu7$mkySXnU`9M-FOq2%8uz}i>Q)W^Yu<5cjl>I5ruB!NB#9G{mot`eRxwOV@AchY=aqXr=zcZS1=~!sYp2Q+264NYcNfJdyVnBv00cakGv0$f?6g|_qhq(*>y9MM$f@xM<bNQwffH{{=L;Hz#jvGASlOLstJN7=3D-cr^UMp=T($`o=(HHP2*oKcTh5)2@fr1LvuGOo%rMQOF^*?Be_T`g5XBOSwc~u*`?A-6)pLhm4_iPUSKr1C%rX$J28uFZF-LIW-MVQ21x)M+ezhPavLZn=24mKW2_{I+W}Y=*E-bEkh?J%U1G4G}8NPF9H47fgqfQF`SU-h>mxmoOu5BG2(kw9&m2}azQ|E74a--1iM`R|v>>QhFbMHo*FfCrN2<#H5a_uS!vLHGGoex$j3*v|@1!(eUO0TvGs_z~*M=vxmen6mP4l`evHiVhN``im6ZNZXxkY#9Q^5)o^;07ST87N=PKr_H1-Kukoz#=cxtv%DMFaS24g&uDcr*_|cHR$&azqaUk(0(=GPpv_xIpU9_!OLEYKQ@n#JH2)lCh-99zeGuxF~H2qt&4@7(m!S)2C{|YNQ})2t7RZfAlzOClLTf{2W*axpLGvAI%t9w)`r@Rk0Jt<@c(L06Og?NN7n@wdwd4v)G=+AKgov&_lrV&hTdYTu#CbWx)47ABVoiX{3n0MKIRvGknn%8e2#C_R<ulS=JYClp=5p$#XkQR-lpesc$=v|P%0l_4CnDxgzxwhs&CX7e(&vx0(c1J!xBY?|C?$v{tFH0A;PDWW!E?#T9`l0@+V;0_>zh5>dQ=h;oj3y{n^tN!DXDeNet=&r@_q<22uuXTwZUMVln(o<7gI~!GkPc1k(!+(@i<A!1xFdyn-YxqZG_GC?N0)FXa!81ZJJdA95A}bi}5aHVHs3!vNgBNb{ysw#dZKeNlVi!EB{0^0SzJ=II&##fJpo7Z30o#O^Wy)qv<N7sV^Mlq@M;6LyAOCfWi#&M5<zG@i0FbuZ^G>K1khH1cP@3j#6o#WQy5romYR8ss8?A!PjDGy0h<X5d2KfCWVXb>WfJKNwr_JRvGwd5bvWKQnaYf(&TxgEj^)TY2%pSZ7SWeYcD=4<XA37m%8Hpzed&4H?+tZSEy7Lu?KRlV|~hr7W3w%MeFG(>=Ly&p{ia1<1$=ceA)C0ok<EMF>XQEUQ71F3@Ep!j0St=PE{iH*`L6x}}Rrh9}Mm@F2w%9;JZ7qmWH_%4NNzpvWMw>uI=51K=yqzYNkixzP}nR0E2_1p45|2S{AtOJ-|BWJF)o0287Dn-EpFEkR?DYLg{Msuw|=afw_36a!PC`9XR?#s=aF#R$XD^%(-zrQWM6T5k_+LCH{7-8!_l=EscZVZYgy{txg5$jnV+jXy`Qcr6h#fV;p01)#|#Gk_dtxdZegt%<=N7`gc(gTM(y)jRVrqR@a`bBOa&9P}biy$LWLn&4F11<Hf8fZS;9r&=0$i}XCsBtRe`Oc<YNASs`F2)j5XJ#}U<ki`1z8blAp2srbS0!AVfkLfr72-dy>9%T0f0lXlD7!BOpQ{gXwV8L5KW<%%fu3MoupZHz_tSEB3fldd}U{?oJCTvI4GcCm?zf~-8Eq+j|nWm+}CLVCP+20J`TW04w(|B=X`x6Nt?R*6oF}n(f3RV%tT4tp!7az4TFIjDk#9nDGLifBqC$`Oh4Dr@{2F`b9WQo^dzxAa%906^PR*(s<T`BAzf%vl5ef=SbVqT@9v1SqK5}Ibk2P(UX+^?NQ#;Si3q!cDcQ)VO<M(aqbX&8gRB$e7Mg!<=RN}f*wN(*c05Q2;PmFkieZEpe7&y}E31(X!pFcC0eYJ#l>1`tPJutE+yYRppTB3_O=gCqIe>qC@aHr92$tv9%1Enu2OlqIXLRWsdT|FAjg_IqxxKY|FZ|5c|AkU#_5-^M{?$i@=hkF>8?0tN;o8svxj(3&?x8;Y6`m4gp%jgaN5AUoHDcvN{36hBA@QfAgDsmYm*Kn>806JB5c2<E^*ZTDFdeAHZ1`V&Ve4qNCXW4(0RUW&eeVQ%XOU}l+<#JU9qY6b+k&7at4yOtS4)qL1#jkG$no`D;44gr=?(a=ym=b9}`+qw?ZYZuHh7^_m=t-17rtcXDtH`k$tl9`?}^pmDw45#N{X}kqcn6hR{7LK%$;4~iXjLuQ924{$cHf3SB`}*imJA;5J5%CcM2N&c5=$^9q1p38*C@%$KrOP=>$R>;<(CFY0oIxn0^%2Ja-KRP819T_~JgJiyyjSqep5B14cKei`Lf(iWc+}9&5axhmC3hFZ*7v~zzsa23D+zbVhi?S2Eufl>1=JXC$bboml8|<epv}EG5<~vP8%R>QQ?Q}Ya^digc8<X-{w_XO8c}6OAa8#YES}*nl`2^Z5vCaFayARDA>_%EdMo2Ji)NxnBW2;tEQ^Pt((tPtFEgtO%52C_tI7+*_(pZ)yrZIj8U+<vI66|rUNXgBo@+thBSBX=Pa@?-Az1v7iZ)}O16{>@MN5))ESd^5EKqjlTE+1CaQNCCwg$~n>xJ7Kv|e<->bSk;Q3n*o-@WV(3N2AiuV_Rw?&g6amHkLmG39mXg-al2W%Q-D3K>doO1GlRGBd3wxb*?}0;1qs?$Wp@ZE@lyH!gy5Bny_RZeVez#OiB#+YubDI+q(HQ1s~J68TE#8N=MavLS*2C;mil*7Z}TzIRV4dWuE5)2!d!)1g?5i|{q{+yDOlr?-E2|C8H4-2O&4MSK1Be^JRVZ+`{9zrFoI7tHKso>M3g>NxcPW&B|7Ck1Zkk-Jh6^3NOuYDySXQbO1!R&Wq+(x6ERcllKef!8=GV}4o&v}pi>QP3Q5QvwBGlfmytQkRU$AkSyby$EdG92Zbvg1%+k?*>(zfq_Wb!UI`jA%>$o{so7<+wSy68V3%s6Ht6!U1kC2=o~_i{5_1%fO*gI_uN&VCGi|7&nUAYzTz{)vzb?@ejgBYMVB7t-=+*mm>_Q*H9>}(&pK`k&>Cuv_NZ2SSby|r@ALZ)@7EqZs*j_?{&Of7NT75c!Xrxzm-4i(Yf2t<an;C(FLEyBIwihPbPZP|U*TMEH3H=9jKHS=rE%OJjND=W<)GC8kNB(RVYfZrG8G9x0vj?QlD%-^fyIVlfygd1Pfh}`Ggy6~`NF%wIZ7MaC3mW5dITI|8Z>uMn#9YqbFlQlV_?>yMLsoRJb9xarG#%|Mbi{%U``IzjEKe-#C+4tq>g3T$#@GzA!XTk>r```e3I;TbJQGmMye*QGz6?8AJZ(0I1HvYRRG8R!*1(qA!I50PE)?2qk(g&Kua-=0_Xx5ORI}!@q}VWAKEHaWvS~S)?&4UlKn~-FnEaAWmWT}b_%{AGU@l|&*jy=fwyini<OdouVb1v^0&0B^Eko?xr78S%lluUI{$7_(u>m^6i+CMrMr#BT>}k)uuovzGVW#93m#`H1M<Ba(Hh1A2rPi7V&6q!1T0Jy4cQ#q;G9TuLNq}lg{0apBo?&cP3p)>7@N&8Ug4c7tTwYWwt~?rCf3FpS?uQ7odV|q?-?SSj~!_?(;h>g_{8wr972{Hc*L$TlLkl{Gw2isrzT`B0n?%`Nfk#0<P`PNMFeq-yYK?Pf^$)I8YgII!8BDWSF-ghY_0aQjCf;Q=}s$Msr8G_R$3^d;;N?17+DN%a%!Aht`c<qsbWeb#@e~ZBDMDn%m?tZODZg2NC4DAwBS}<wLl=~vCmH~s1x99Vy6pYa^xwAzYPj<o*JfE@|keXgcY*Wb8qkS2cW0lj<<NMYE*ExAe0Q!7*lv&W*`TYURRb>^5(O7W?X_0sZ+tr>R5)};pNF*@puoWz%14T?Q?eR2WQ|#8tVzpE<q2(k;{jW6Z}%;PP9ZYT0ZmhNf3cL6a1yjHnJkrqSZby1H6^60er!(!nRan1uG6mwu1?&X^$NN9UjWYSZR#`hDbuZ8E<j<Zd9p0-pXPuHrURJMlnA;BN{iPIBu7)K{)jAu1u>u7jjw3!Q@Jkt<!#_Oh74!D1VK}AmozbRP;NqA|@}Z+P*2c#R>Re;=6%^NU{Ju{UGw=tML|J85aG`gA^>onE{r7W(|nB42!yEIko#nG0Ke<i;NU6jAa8&D;AZEVk5Vl6{4${H#Q6ip-Jo3KpuD}eIZQTxP`}=#|718-41#(nDdAjZxebLbn$&Z9<{Z#9%YUx!Gx=?%Q?A66UvBu8!s_)Y_GUE(i_W(qJYnr>qT<T5ZO6P@%t=o1VNT~{F2>>r!EZdT0Hjw>@1A0#H-9R(W@H1f`4jXc}axxI^Jr2<F0imU-p_`L22{pVTYW`wQd{w{e@4z!(HYb6bt*?6a#?WyILPr0HBFt0F^9ddHXV8R~pVAQBcsj<nYsULQOg0NZ7mD=p0mnSbTyfklbLxMCgDXG_o`~w4jnLZ4!hb@RNqh4fF=gnIBIx_yKQXx(vzvO>OP&?if_HsX0%8k72m_68IhTD7c>bJ{E)wg01)}bt1s}$XlQe;W#@H2nE%_JXMB*ANXzf<oM1L42}U8-+@>P!9{1f_St9J?vKY~|IPh(JNUCFfBxOBO&sByP=^z}x13MV<fhMXC5;&f*M<?M5G!u$qxxQ>R)hb2qnp@9L*%eZ^&_Z`?yx^31Ps$o!K5;yX4PvZAm%H`6Um1ekPxx=^O_IMZGER!=d_qDBe9xw9?UX~N|_azZ^RZGg5x^{D)3Jkn|%=l+n_66j#|7H#!B+V+>Rg$=Dg-_#+~52D`7<VcR=N0uNzS+M#<}a5WOSv)g*rW&D^e=`z8Eqe<H%u5GHmyiqYo;|Ea*yEMvdmoY#%A(8lj0Fj~*JiPBlL^Zco9y+K2UkwHUmrh&KHi!b9em;_0Bp<6f1OB#BFY1Ck<TSS3|zPAG|L6GSdbYHx^Gi`4DM)5JwC`H61RX8?43+KXlvPkV2NVjqAJh`?h>*P2W<^j(h?3b*=874^(2^~2}-==rMLM;F^^tDu?wf<#NgoTniySrL5yaKxo9W6rIugMqpV4!EH$GKNSl22+SqGdlQj+eNxAq=^HB9wMn#P_Qbj$v(%!htR9-5n5akpPiVv@4@%_p+|PeS4=#+wX#uesc)6h^yYd%~kB36J0T~x}}#bw0;WiH^d@7OA9E{3YOsHnq%nAAXY3#uC_GA&}60TaUBq@plF9II?K+L4uodQ>nWD}PND1o(g#%7y2jwNa+WDEoUGuK<VDKLdN{}l*O@Y#BIX87E}bo>GE8u<4{Y=pi`l-D>+{@21ER@C7^<R7@(Sf4V2>g^a%LET?B_A7!H0LPsiYKK@kY|RjKwv_5RfPrW-%09(>K6MqN2>0rsZE1oUbJ`kl+|To#ZN1e6b`^Pwg~@2AGtP9iiCAr7rG3v%)h5eSos__U&43RBM`_eWt!XacUJJ5*gOOHYH`VB-c3_%{;1SF$k+aK?e+;8T+0YZ?LQ(K4ozOM`01rhT6kB)64-D978sbTGZv|cR9Bxe8DT`9&H^+EKr4ytHO&OLPgdq6cD=UI+JQi!d{~=6P7N+%n$?QW3$lKrIzS~bE0H2p{3W537ccXhWJez<w{g$TBJl9)X#3cR+GKF+i0Xq7P`#g^u?4rMhe|4WW_;3pgCT#<7V0BTq92rN_RM~90;<AnWsq<HLMeSJGD4f8hNi}%qiKq#<#e3lrgPAB8$<_f{zE+n?UnqQ$AzseStEaR@DIMfK?e66-i=IUhi-QT0>$mr?_03@2UB23GG?3d+vp^T{Pdg9>vgsPPKFIlA#+7u0519$`vjnU+zW%P|t9aK}0JrVtiJ<#)KgNI{rY=C9Vsj7(nz(i@7i$i!akdjT{;+?PE7cNZNn_&9gWTvtS_uvwVl9r_matuR*i`*anz9<S5vR8Hju*iwj+!#ZLrfRNb4!k1Jjp(2{gzt}21<YlumyONT>T)fAEcnC4}*9ikRFHEX&|K;t^Z5+r8M$*HJvbsmJw;1wP_m@mjNUXc=B%T)E~oom$KWfhHF`UD`Yu>=Bw1z!~-uy(}Jwj%)VV?S&4ezcxgG(>x`OwUQZn)_n>AJDi0jHoDeE}#iD4^$n9MUhZ|@C>7a4mOEm7Gyx&>xyo?KF}#TZD_aueEY-upTGa<`~P<P``h2Y|HbXEwA(-2{_E}Up!lcne?i~1_kWLN?|%j*fB*icx4(p^e|Z02ZhsAxalP&Kmr(g9?|)%w`ZiZb+q(8|KlvZ@n#J3>NhO;{y7WNT4Cv(#8vX;|e|P(<+kXNKes%jV?|-J<{&4$S=<8?j`@8r56^j2r#Zd3}(CNRx$Df&c16TU>+y8m{tM@-8Ft`7NxY6p~|Al8Up!ffIWsF#qkCBfM#`KHZ{{t<55M=lbf<#ciM!<SOS<aH)B5*1OCim+t(yTlzv4pCiX%Gek#gIFkJn}~ubBWm<OhM|Oea1^|Fu%Z^sabw?pyvt{Zehz%OkQYv-yh{!jRCp!$KVnOAn#0aBr*4~z@(3x@MZqen&)ti+s-lgU<pKEAt+Rc3etTjnPFm~h(JII3a3B|y&KG2R+cxtG|Qipe1Ti69a{7BY<2xmTeJTFE6T<(Ew5Q|2qM9*EZQR`fbeu8_$1KQfC{GL)GfW)YrW_X+@tRBh_)}3PJ_s83bu&93<<Yx774gBc5R^Nk>TD-3u~6T#Ra9vNtm53Cy`OACNrIcS@g;10K}qqB%YBfojHO8dTGtq`(CVHr{i&?f9PXAAIhRPZzIxZ-6Q<b%}S3rPF+oG@?6vqEM72WZOlIN5*IVk76<u9)vs(I0rXlTB0UxXsZ(C6UrCNyrGYe$yPHNq%FxBLXU_+;<;{VZmkx#z#Yoxn4PI~GlA_iBq*gSj4@%~NU8Dyju=Qg%_luF?7Us@C&$m-#A|{2=Rd*GlpF#c#-*=W;8jr!zK@x5V12gCQ;BNfKp_F^Zy~XgxRyY_XTndW5nT_!LPEqeKHmPN>e{sqpc(B1aiHEKJaYx@Mn3xy7F66SLdvs8^V<o%Hae7M0-0_yq^-{Oj?!1->>~4F7Q2~?N|NTi;SbLnJ%GT2CCS=g@4D8U(6${SJv&Q{eZM^m5|NXNDRt`+!?XQLD1q=Ilmzq7%|H2(fL;LfUZupQ7n@>B3a=4%_okUoT@r2^A@i@Kf;6KK}@nbN8$&-^GqadAbgYAN1K8NG6ok29&0u+G4c^k3y2Ze7uKG4A@(Hmfw+0A%t2<TNPXs9=}|0HLlO4(oE{zfN1rBeL<AOA?_3Z8xo{?I>gQlfA6OY&Q&*$?oQ1LjT~6#g8Mz5M}v7iBApup%fm$cx6jbYv6R7EKofN7Hj70kIM?VjMJp0Pt$UKZb72Pjs9M{giL4&=cCNq0^=X`KiLxVmU^dI(>C1X1vAe{Si6lfh+GZPtbBSRVHwh$y29ZtkC8yaKb;<CHJEL7`z~?`rG-YTZOXV{t22jkR?l*X*nBTH4k5QRP|D{NOa?II!%HF3ea|%OhKq=;_cnHyTW7GH4l_^GO}|!K9B$;%KkRxY;yAB@z&{G;FK+tp(h~n1oVliLl>e4jf1y$H?F!JTsnKTy@$1WZEq*3gEq<Gfb@^Y^<0AtTZ8WL=+7Dw_tJN88IQ(c8l_<vE92mYFtmANeo{Z(Hs&XLr`!5x-h3h0N=02qe->--m1q56O%-!n2UD;;Ke?BSO{>{@@d1k?ax80ILEL8_9@xAJXVC*2f-jNN5D6pkhQXs~kSJBjJkhcMJ2-$a&PyQvhLKmc5a=Hf3W4Sa`i5^}arEFLuy|f7$EEQ}@|af#-1XzmpxbW?RkYR_9B<*SexVgErS|w!6~D$~+>!u`U{)33_doj!SqMM@f^LHo{ovB(X$ac8qeFCVHh2-(yshd)mInSw>hSV!tK;(78+AvA`Q-hGa(v3Nyoiys`4YqQFpcpLV#<#SV+xOFY<Wg5ig6?Fl1|x7<3y&@Dh%QI{t?6Fb0eF?{>>-*M|c1yzS`l3Lqgq}#^G`vrS{xg7{;{~n9dX9jcwc47MHsrWh0s2NX5fRaQe<P*G<)5A0@AGZF_IuzIpdi<m9vr`mfe$E6gsW=N_`t%DEhQzyxBA<~Q2Y<~JRU)-;Qa72??Yj<`|>&pj?D;t(;+*2|QoGBlysr2v@5%Vf$oE>4zd5YdTCFY`n)*280OJN&?qhKH5t9L*BGw4VatHXgR=^+#H=1cag+U?;J?n6`TGL%fNlL39++^$pN6PJ-`w9X!*OR<j@9rgVKmiZPX?rEHqe@lCP2g)Ysp<YsG2qvO&OZ+am%d*cbwFqp`_-pBB|VH>!7w=}ueR#ZIC<{=LZ6Iu7g=;-j6N<^Jy65`fBswFEy8EOy<e(Ah2KJcx07S(gVOT%J|I-jU<B)5(G0UdEQ<U1JaQMc7R1XiK*Vh#=kuQ$M}RcQa;I2!c(BVMlW#*1v%`+jHQeb07~%E)7US9lO*-}0l;@#I^xK?UNdo}+Igxov+rU!(?nwpf%x<mY<nGzj=zB^D-s@yvM2kD^(#aG9RVV`<z^rW4n=uIaByPhoLmV}6PTM;qlG{it))AAIe$4*R{1K8}jbS}DtLX(Dw9TRO6glt?p($Mb`BuG|so$m)~|*PGv<#JKIJAl18<Ua|`_CrP!7q@we8#g^g=>k`E)2O>6rZahMCK_`Gnf-Z0~H@HeDI!4|z^xOQ#RUXkLqnrqC;lXwav`c=TC{Aq_T?R=Uom`wcmog{`bF_pCE~+WxJasl60^Znc*l9rk;(por8k=*e1Ha>fMeaE`iTCz4H|@Xbbp~$d2%;A}0E1cyl@hQaohiHmCHfyg`OFs~vxA6MuJp}#bVnT*85=>-bX{Ft$?39_<>r=vKN7XuJRHhl6jZ=X8esJT;OHG(o3VkRB{h(hP;UToc)-S};S?B%gK~H^2L$sKP!NY(MqNB8Z8p|JSZ$FT<KuXN8_^gkV|o9W(6a5PV2XhenN$)m-TP>Rm6PjGCrBkQey}~uyy-b8^ehITK`O71u=xr5#e!>XaR`;R$DGA^Wm4v1B?-S*53LG9L0s_XpJIh!Vu_9?x*9OC1c95r9esP1_3C>$G)|$<rZ`fEZuXFz1hNB$CC85UQSBM<x6xKC7Y46y?qgBuWFr4ioUuI~G@l<e>ENh~tBTCwS}M;X0`_z*f%9hb$$R`ldRoy^K&wd#eg&=dzALg0bKF4eyK*FGizgna;k%&sQ|s>Ciz|FEOWRmmA#In=*H^iH-q&JyOEf||#TzE@Ymlhd4yC25iO@&n_wLbZ1#P>=)D@nzqYD`5ej+s&8hLowjBZefXw#JfkCZwH>MUJ&e4(61Qn{*1+|rTLv2yN`5BEfesRW7Ur_a>y)9Rd8=v1lw=@VN?x=dHnFdv&C!E<Fna>~;y>L@nw%g&(JIdt<w<$}MX#F5t}=BJHCV|k0Ba=V7e5^~dz7N_~L-9_bIfo;9f@#d{mZ$ybj0?E&RLV*stwA*Qesgidzs6{mEuDqoNX{vt4ReKj$T~RjhnNG*!<rYu_XWNy8gKyIE_m98U<&JvcDJdt`dAWLoJ*UOKbV5o8-1(VMt9%mo7&QAcU8NC`Xz;*Qt2xKb;c#Dj)gOF0e9-~R`1<J36=>oh_O<??`@Gw09=hPAwO(?H?t?Sz;w4q?EAZbsL%r-RaVb-55$8PHouSZWhKWL&YU1XPw|%$sx^>8%=c{wZmmR=xNkCqRB7DQQZh)p&#8=#XDR?#2_+1Xtuz>pHS0v<nEq+w&|B&~b+1h{+dep7Z8J*7S?htotrwf=>#-juXU`R928BBp%#P8`;uSequ7Nf_Z;C60^F_uxn&>s5AZ7&iOZ4!s7;QGgM>qyF%!{}HdFsIM2j^VpNeXt-m3xqYf;ns~Dk@BrB;yzBin@7fCz_U0AM_i;L`6He%mlh~M!|VB>FqhL@Z`9tY31ja05FA|7Jf~~VQj3gNEq?g$p>@{+m%*L+>&~T9W$iPqxcr45EmMn;BPuEq{p1+EVK3vIiXQlnHH*VAzH-H7VyU=+uyW^!IEa9!t9x<w4AV~hSOL5>+aOrD<ai^F7Vx_d%6FEeY|YhhD)mlQiFcY`w^vfQ6e=Jl9jeBo1#$BTv7e=PB(oBa88pEb`bea{Ox-HX4*p}VCeicxuFg}Ldb!ZHXgd(@C;|nW^8HO-q)3f$;_&hjVuW3OD+W$r=3OwY^V-huJfff;Ii;b*@Xy-Xww4yRM9E#v;@T`czd&n|B#z<^3x%U+(<l=M-KPRqx>8LBh}FnPR@%Ws{2-A0SVSHnfS2OZol*_~w&}TGb$t6%*_?mLPkHf+5KC7p5KOuyr_3G;J{X$PmFpQ6Hd#<dx9KV@ery>-bQqlYahwuq_;Gk<<L>J@-F%VgC$*hN-p=gw&Aq*Mx|O%5?FOsTh_@-NmXheM5eGt2+~JAW$}B`!e2f=8rszJ&D`j|;L{zT&BU0km^Rd9HxI?Pff7VwnJ6$96D>C0$fBda1%;KP!ODLW?>PH@Smnv8_bGyDC?CLlK&GC|+f-`Ll{q;{8UjcEmHeM^`$k<!}IqMssJ>x}%d*cO6Gna`&yf>=zdW||3j2fr3E>9O?>AUDI?c&WEyEA{6Uy=k}o9k7vI1(ly>AU(Sj^}sWai+J{(9HZRNWvNxi5HGRwE0gZ;+Suh*Wrt`7mt*voyYfNjB`CB@-u}la@3hx^`rTA9JkvWj+%#uoi<)zs+TWzqs!h(MHD8d;MpgvT#h?|1UKPrkSX2qox}nu%m@N&r56Qgl4eWXxM-az6|Y!w@jY9f+4+4*X_00e9d~4@2rm~4N8CyWkDr!}P-)DaVxGv;U-mk$k2|dqP@~oCwY%-+sN=S~#g3T8LhSxHf$*q*+<cA|z~kr~qjNhf1z-|3Hd4Yrl6{q4xN2wVN8RDD+k39e$McuXLA%I=b6~{lNPfHhl&;Ce%_VC>YD>p^@}9fkVvjK6wJG8$Pd|n`;HzSI6M{;>3l9kWWfHm&mtm$ap{t1Lyf?)$zAIFSh+?o^65C&Pz8;z)jN!qCi>T=hq>rU!n=o+-@y+n--snYV)NOH$MHEyxM5I0e{Kp(785^mbP7o=d*d2W>!^QZ@kqK@aUJRMzwwKwobk>>IU*cxRa^_>a1;pzNMq0Nw>eHp2se$(rhZY@HqJ*+^zg;{FZvg{({yc~*egln#OG_^ISzKAu;@%9N*0GigUp$%`Ew>Mi0}KCKryIZF3D-@GYC>^cj_3<>TVKgBS}RxCXt)1LYiGaI40y%0wO_ygM_ll1cZYcJwXIGMkPZKDnl^}bmc&<qzb-{Ihft?NtVM3mQv(U-2ELW@Kv*3qj_$+&(pwiM&pcD!88iW&ghwG5g0SMna>#BwlI>25q~yw!$s6IcXM_Hc$UOjS)77%CUUUW>o|M6hP+>%&dzN^>Y5I6ey+KY<Ak}P`I?6JPe4wC`T-@o(u9UIXfygvcvz%s|#`Ae`vn$$PGSLPuH+%q(@m3oKI_mIYD&!V}6u3AC8mKu<kX}3Ne%aAVy6NBR$Y3g7f1UY-sXHEYo^@Yut22#*JYDU#pvgE|m3Fa9=(yQ!iv!$cs|Isz$*U<aQI{_AG*iC!5PvB10ATrjN3_Ai+ISI?RoSq(s<Q<M+oh|%T-Pl8T*tvw`mSE?*9L7VwRq_ux}INU1HnYT-nAz#o4|aLqn~HlB5mxhE(?HDgU$^qbxa$${9W=Ft!VNhTbO89Iq7d8a2Je$LupDRK-$36BcEcheoLtWkW<mpp;zhXyWS$mcgbK@OSh&D@26~yQ)g<+W>&ekRilj;Yhp~lOkG?=bez3f4Gd|s*L>bN!qubaosqo6zFc)}xSJ|>0WN}yn~<N^HR%s3px;=!1u&kY_h)$4q$HJ|gBLX!p1D7n@W+YD&z`-A7luAflbLQ&APDtV%2pe!-)~w4@xfZF<OJX-aLA7Ufj?S$AI$PVGT^gr=de9=TQ8cu=jF@!{9s1c%Vf^UMIpeRM@rZ`xj4N8K;cKZ5=HSvRGH-+@}AHk$#1sQ8yE!V9pPowM0EHdOoHbD!g&R~kw3m$Gu#TW(m1(_lH+vy1G(uCbkv|Td{K-&Us7FvjYU}z<QIM_fBM0a3TxPF9uHsiN3QS$b+dedRAoD}ygnmeEh%?Zx_SwHGFfoK5150iWIk~o?d9FS=nhAiy6yJxGHbLQ`RX6#{)^jb<nCu*Nh<R+=-Occ)J}Cwq-S_$S1uBeHkqoj0};%0<tkTxTaP6Vh+6#Wc^D@dI=XU%Nh6oC@0@j4zm}MOdQtjA9CYu|^x{P49f3-7bpJv9^Swu3%)Z#G-}e~X`~1-t4}A88|LDQq-sI7vdadS79<lrWgZuRdv&k2G)7fP2!NdCOzP~qR55M>V*R)$-)>n3{@*}$Ga&F8|^x}lAep+1IwK{8j4`8{vGJsqsP3csuG5-Wu7<JJ=_iB3&cItb0r$ymH70u*Xc&uAr6GTC$WyGM`{raQNYc;<1Ps4TUkM4i*K$aE2<%|*{>S_NEaj-)i{H!|wpEQ@BR=+nI^bgmBJgS-zwiFahKCH&Np<23feqODj7N1%L{*85GvLw!p4I{C1ep47PaOuh-_X6Vj=>;^RZ=l*h2Jz^iixX9RU7<U~UDJzte$ST-x;}a#n4aG@d-4gD^H?jGabLvI(T6+iK7TRN753muDh}DyRi@cwrQ}uHyfsMBAuf;M3Rtg45qin`fIH_<V7=mL9H67^V1-HSCBD9Dzj?}euoQ<@_|=UvZ6J4OX}CR(=O?h1Bm$jbLnjibq(Y-bX0iBGY$c=Y3GQaeQY9~*`^wr?f@`0NtzMtbfO7dc9GTTv^%PBRcW~Q!>2Dq3`OVZh;d>V8hIWK@<%Jgp!Zs^gbs#i_&(Fl6&o-O!+*l+t$D(5-tP5k(Pgf@t8Jv3M=TVA03K-M&VP{aa1%#zTElz5u`!n0eEtDP};KKYv{s#o8557Ih5nj8!jF4oMqQGf(<!M#$Nmnpk=Rk^MimrPW#uHp^bWxWUt~z>bP$m=bMSXN4T^Ed(i>Ed(VR9^8j_=g~{}j-G>!D_Aqz*JnxffXN!rbRLD;6FU;hLC&djxE1p!0*ropHX7=wzpXEb5%hPAxpo=>}&}%>MubD3_d{-E~0*El-<Pq;3YtTR3Z}x!#}38*L!bDl@bW`@@%mj!L6A^vRvCQhQ$#twfehM5?xSR&gtJiQ?nr(?Y@|2F-6gFNV9JiX*o2qog$Q{3D&`vT?^`Sw!W|4v;CO3g6f-u&Mr`g4I8zK)3mG#kwye5TP&W)5=B-K2v|ZqI9U-(%a49i>LkOpuH{x;F>SN-P8Cd20Z*Bg;^+5egO`8dSaQHjtkS@uB6BtIk>S3k<Ol!j}!upWFO>AqDsZpl#tPVUtth2y9@{kENp}vc5!56R}2>k0U||{r0z*rv09&a+Jp`=VbA<@)0%T^d5w~EjBqc-8a*lgXh8+3Dys_#+TYBpg2hCHQC^#tV-z+$&k%#6c-m~cNBwq5ToooP3jb_k{}l<%Yy8=VJC%tmlIZIuE)O-3P(1y=!RIlHD~iD3IqrVs#9QHa6?4=m{|TrB4^gJH0QN>G@l<~YPA@9)cPoDYk5Y@g%?8G&dH(c4pwEWMVmXqpx}8^5oq_uW{sw|c^M!q_VuiC-5;LL$-jr0%ddAVF#94_%P|sekWA#c-OU+5qB;Bj+S@&x9toyY({QsVb2mAZIuaEjKhcY)o`;>-N=31YAa2)Bz=kfT<W7IHhxBYU^73)K5wtA_7(hDHgE3w;4-$stx*7vo}YjAA@XVRvw<3Ydul4s-BZtW7wwohT)`4XP`*LG$J{&ivJ<PB}J(;JjEo!RnlESThiTDo-c^u|n-psvR^{Egyw{LeVj8FYE{0hiz4Idij#fod}U0FKwm&gTu8mD&(0@|802XKOHE%qY$)lFr~k;Zn3qe-%Y<p!;P2!t#21ORgqho5Wagx|yYJ`#0AvH8*#@sqH*+$KxGu=lj!b-QtkU;xC5+X^4VA3i^GgY~F@oBQy5y;h(s9_x}M;oQc-')).decode())
ROOT=pathlib.Path('/opt/az-baze-auth')
SERVICE='az-baze-auth.service'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def status():return subprocess.run(['systemctl','is-active','--quiet',SERVICE]).returncode==0
def health():
    import http.client
    for _ in range(25):
        c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
        try:
            if status():
                c.request('GET','/health',headers={'Host':'az-baze.ru'})
                if c.getresponse().status==200:return
        except (OSError,http.client.HTTPException):pass
        finally:c.close()
        time.sleep(1)
    raise RuntimeError('AZ_HEALTH_FAILED')
def audit(mode,candidate):
    pid=int(subprocess.check_output(['systemctl','show',SERVICE,'-p','MainPID','--value'],text=True).strip())
    need(pid>1,'SERVICE_PID_MISSING')
    env=(pathlib.Path('/proc')/str(pid)/'environ').read_bytes();settings={}
    for entry in env.split(b'\0'):
        if b'=' not in entry:continue
        k,v=entry.split(b'=',1)
        if k.startswith((b'AZBAZE_',b'AZ_BAZE_',b'AZ_',b'IDENT_')):
            try:settings[k.decode()]=v.decode()
            except UnicodeError:pass
    del env
    dbpath=pathlib.Path(settings.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    need(dbpath.is_absolute() and dbpath.is_file(),'AUTH_DB_NOT_FOUND')
    uid=pwd.getpwnam('azadmin').pw_uid;gid=grp.getgrnam('www-data').gr_gid
    with tempfile.TemporaryDirectory(prefix='az-readonly-r6-') as tmp:
        d=pathlib.Path(tmp);os.chmod(d,0o700);dest=d/'auth-copy.db'
        src=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=10);out=sqlite3.connect(str(dest),timeout=10)
        try:src.execute('PRAGMA query_only=ON');src.backup(out)
        finally:out.close();src.close()
        os.chmod(dest,0o600);os.chown(dest,uid,gid)
        def write(p,b):
            p.write_bytes(b);os.chmod(p,0o600);os.chown(p,uid,gid)
        for name in ('sandbox.py','shadow.py','xlsx_memory.py','retail_report.py'):write(d/name,PAYLOAD[name].encode())
        
        if mode=='PREFLIGHT':
            for name in ('report_storage.py','index.html'):write(d/name,candidate[name])
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_RETAIL_PAID_SHADOW_BEGIN='+mode+'; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d),mode],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_RETAIL_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_RETAIL_PAID_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_RETAIL_PAID_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)








def atomic_replace(path,content,st):
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.retail-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));os.fchown(f.fileno(),st.st_uid,st.st_gid)
            f.write(content);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        dfd=os.open(path.parent,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(name):os.unlink(name)


SITE=pathlib.Path('/var/www/az-baze.ru/reports')
def path_for(name):
    return (ROOT if name.endswith('.py') else SITE)/name
def file_bytes(p):
    need(p.is_file() and p.resolve()==p and not p.is_symlink(),'FILE_PATH_INVALID '+p.name)
    return p.read_bytes()
def digest(b):return hashlib.sha256(b).hexdigest()
def verify_paths(expected):
    for p,h in expected.items():
        if h is None:need(not os.path.lexists(p),'UNEXPECTED_FILE '+p.name)
        else:need(digest(file_bytes(p))==h,'RUNTIME_HASH_CHANGED '+p.name)
def main():
    need(os.geteuid()==0 and socket.gethostname().split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    health()
    paths={n:path_for(n) for n in ('report_storage.py','index.html','period-view.js','retail_report.py','management-retail-paid.js')}
    names=('report_storage.py','index.html','period-view.js')
    additions=('retail_report.py','management-retail-paid.js')
    original={n:file_bytes(paths[n]) for n in names}
    stats={n:paths[n].stat() for n in names}
    protect_names=('ident_retail.py','ident_az_reports.py','ident_az_v2.py','ident_ztl.py','az_readonly_access.py','completed_visit_totals.py','cash_payments.py','server.py','app.py','management-ident-daily.js','doctor-balance.js')
    protected={path_for(n):digest(file_bytes(path_for(n))) for n in protect_names}
    need(protected[path_for('ident_retail.py')]=='5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2','RETAIL_RECEIVER_VERSION_CHANGED')
    # No alternative receiver, no import of registration, no state writes.
    need(b'ident_retail.register(app)' in original['report_storage.py'],'RETAIL_RECEIVER_NOT_REGISTERED')
    ns={};exec(compile(PAYLOAD['patch_runtime.py'],'patch_runtime.py','exec'),ns)
    if all(os.path.lexists(paths[n]) for n in additions):
        need(all(file_bytes(paths[n])==PAYLOAD[n].encode() for n in additions),'UNKNOWN_EXISTING_CONSUMER')
        need(b'retailCreditedPayments=retail_report.read_projection(),' in original['report_storage.py'] and b'azManagementRetailPaid?.configure(payload.retailCreditedPayments)' in original['report_storage.py'] and b'management-retail-paid.js?v=20270102-r1' in original['index.html'] and b'azManagementRetailPaid?.period(' in original['period-view.js'],'INCOMPLETE_PRIOR_INSTALL')
        audit('INSTALLED',{})
        print('AZ_RETAIL_PAID_REPORT_R1=ALREADY_INSTALLED; REAUDIT_PASS; NO_RESTART',flush=True)
        return
    initial={**protected,**{paths[n]:digest(original[n]) for n in names},**{paths[n]:None for n in additions}}
    verify_paths(initial)
    candidate={n:ns[f](original[n].decode()).encode() for n,f in zip(names,('report','index','period'))}
    candidate.update({n:PAYLOAD[n].encode() for n in additions})
    for n in names:print('BASE_SHA256 '+n+'='+initial[paths[n]],flush=True)
    for n in ('report_storage.py','retail_report.py'):compile(candidate[n],n,'exec')
    if shutil.which('node'):
        for n in ('period-view.js','management-retail-paid.js'):
            subprocess.run(['node','--check','-'],input=candidate[n],check=True,timeout=30)
        print('JAVASCRIPT_SYNTAX=PASS',flush=True)
    else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
    audit('PREFLIGHT',candidate)
    verify_paths(initial);health()
    print('AZ_RETAIL_PAID_REPORT_PREFLIGHT=PASS; EXACT_SOURCE; OTHER_REPORT_VALUES_IDENTICAL; NO_PRODUCTION_WRITES',flush=True)
    backup=pathlib.Path(tempfile.mkdtemp(prefix='retail-paid-report-r1-',dir='/var/backups/az-baze'))
    os.chmod(backup,0o700)
    for n in names:
        (backup/n).write_bytes(original[n]);os.chmod(backup/n,0o600)
    print('BACKUP='+str(backup),flush=True)
    committed=[]
    final={**protected,**{paths[n]:digest(b) for n,b in candidate.items()}}
    try:
        verify_paths(initial)
        # New module/script must exist before their callers reference them.
        for n in (*additions,'period-view.js','index.html','report_storage.py'):
            verify_paths({paths[n]:initial[paths[n]]})
            st=stats[n] if n in stats else stats['report_storage.py' if n.endswith('.py') else 'index.html']
            # Track even if directory fsync fails following the atomic rename.
            committed.append(n)
            atomic_replace(paths[n],candidate[n],st)
        verify_paths(final)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health();verify_paths(final)
        audit('INSTALLED',{})
        verify_paths(final);health()
    except BaseException:
        for n in reversed(committed):
            p=paths[n]
            if n in original:
                if p.is_file() and sha(p)==digest(candidate[n]):atomic_replace(p,original[n],stats[n])
                elif p.is_file() and sha(p)==digest(original[n]):pass
                else:raise RuntimeError('ROLLBACK_UNKNOWN_FILE '+n)
            elif os.path.lexists(p):
                need(p.is_file() and not p.is_symlink() and sha(p)==digest(candidate[n]),'ROLLBACK_UNKNOWN_FILE '+n)
                p.unlink()
        verify_paths(initial)
        subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        health()
        print('AZ_RETAIL_PAID_REPORT_ROLLBACK=PASS',flush=True)
        raise
    for n in candidate:print('RUNTIME_SHA256 '+n+'='+final[paths[n]],flush=True)
    print('AZ_RETAIL_PAID_REPORT_R1=PASS; LATEST_MONTHLY_SNAPSHOT_ONLY; NO_DUPLICATES; OTHER_REPORT_VALUES_ACL_RECEIVERS_UNCHANGED; NO_DATA_WRITES; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
if __name__=='__main__':main()
