#!/usr/bin/env python3
import os,socket,sys,json,hashlib,pathlib,sqlite3,subprocess,tempfile,pwd,grp,zlib,base64,stat,time,fcntl,shutil
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-p;vX>;31mf&B3-Ma<Af*?|M*=4F=Eltuk*Al5A>9VUt4FV)U2_+C<0iX`s+UV(yjgF1pn2FukuNxct4|+SMclwy=iP&Et|AqM_``*h;AaT%kpLGaV9xq?MJ2M~O-A$a(okdsX>iTX=xjUtQ`(ctgL7+Iwxfh3Cu<eD5D4u(+5_^uj9fiTQvhV{hxlU4Vscb1>v>kfsWfY(9z^!-X%@z1I$2Mk89Q$5uPQ#J+!`hF%L^<%o^_3F%v&5Uvqvgs}29dIg{R=1cl+amv$;z2~hQgY6l{9w3#P`BfS%-dVC{e5|qcuE+p67b5$$*}Q{&E$?sWMNmSI~=-C>?`8nCsLJ48@D%FoODtp{xQYg)uFumuWZ;oFq}&@o8td(mLiijo0&Z9ea9f8Y=LQz3{!jO>FB}Q=Rx!H9F?pUi)FH8=4xe*fW20opimloxIG$2l?w+;q}QhJZz6&_PTcOZ>&etuzhead~G$Z9xWD&2K+M(U2mcEMx(({3-wm)0ZgINxPnh#;&<h}60$Nrn=(xR4A`Ap9kbItIM4=B=o#z8vuXU+Bwl-ZR!S67rTIuAb64G1!{o(aynbo|HVDPmu^89=-IKjaF_?EOW?`X=$an2kwLMNUHk6Hm3(rPUD78O7b7Ff{Y`?ae+#kSH?JQmgp6$4<4fN?;m%3pP8u^IC{ARD<=4jX-OnM`YQH@>%s?_`^!3iSAtp%dkEEW6o*u21V67MtG6D38HNGhy7e?c^4uHtzbX!pM|nnnZv)$dr1R_yqRrwqrvIF4fAms2lgq@wADIvCo6-fR14)c<Cza<ZAHS5}!OG@^Dr>n@CtcdvNkBVcfU>9HQvaj(-E9v<2KL4P9J46O#cLHY+&YdG=7e7T}g7#`NN2r9GJ?sR%%BW4oFwVpXalJPdR1u`uHDnfS3-mRC`r|69OG`(;hxt^x$d1V~Wdiixj>Vv-)K-7-&)!^k|_<CTEza4h~J+``q9q7eIm>9_40f||h3hy;_4KSc%M{rgAgwTozQ9Ky4l20(TWNoHd4d%jNqK8na8!#ZFi7mr-)>^}W+v2F>oIdKOaP;b+$H%p$!cCIKS}db3+_IYNDUGis{QZd3gp;0ORb}a1D>F}tR$d5t2}HSa8T+Xpo`TE=EtUFFNSXp9c{ry>Q*LT#AGIeh6i|MEpm+&0pQ|=(GlA!&<A=)1i<f?yqMFI7V{e=q00E~Ud=(AVfETJplW7DmbW+vW)%6kqVAVz7usTs<4(->Y;o#s~gYHM&*CTe<8THx|b~_op8g$rg`{<}Q=$6|g8UXqiAaOMYkQteFF|bqmqvvcOYFL(lSTB)U3fu(D?W8bCpf**2=J4oQ|DdOWB&d)!lx}?z5GaKI%RSA2_s%U<<xuRh85C3JDU0k*+&p}czr=g!EusSJFz~~3et|Y(kEn%RvS;jLdG7i#`-|_F_(XMi&E$GXkNgU6mgiyQvcK>&KU>1nLcYLTaRXyGi!MWa#!DbSQDwN^-{mjhCJ;AkWEu81Q5Nh973e0!yTnVca6XhEyIW*;K(x_?$G^)D3;BUrPiy(ItE~KsD7E7V#05@+oyHz;8Pu^^xkZAn;WCfHg?|b+;{D2>pR+dYgwYC&j~aqU;G}h!fZ7HD1a{$txZp@&);)0{V-cDTy?Lt4eBjH#2lFpfocY{arTp@MmtHwATZtFCX+)Q0a>}lF6GQv?4P5=mUdJFB5WMv&e*}}#i}T0WJH;+zWd#=J+yj#|ntMrNUo35uE#3v-$X&QLFvP;;_t>eO_@^OAkaHh~kg~t0beXLdU_xJm21N$7;g-ZdC|iC%BP?Ayt0-ib1)6ex3OIK`8iSQBJ-DE(Q%^kou#Qp(TNXDq0JU&H-201bQn2~c(urY)yd?lktOW#?c=5tn2RIU%?%B0{2GS5UKuSiqoksZ^;7v1G1)#L`q8KFZ0$D~Z+{(0YCSt^QO=T0O8Y-V;xMP$6H-cT^Rxl{sa^8fyjMobSiWGu(H4oN_4|L_Y7k(1O*9wA?D1cFzKo{(IACU`m>6ywH3DM;xK!wPS%?K+@m!L98l-U|M)d|7RxIn4^jDf09Tt7J{WdnYNq=aGU>H-^9h1_dOQg0V^K|xWL%{tV#`lpoV!LZ#G_7Bho@XU3q#-5|LSSju^fVsdN1;ELLrvW-nGXv;HN*kR$P;$#v3XT)7s&nd~N1*_^mf+_lIOtWBI5QwTRKba|1DFSH0lrbXPn9HeR>@hEiUt9NFkx(>0i|s2!R=z0bmW;qM-t0>SHOD6MnIVt<S-JVm`}$V0B7w7ph53GM}Xr8;G=<gd&2DnU@Umb(X6SA+*KoRmNVCBffhw-*U;!79PFq7%FNs5<#a>R$?qji+=w1F8oF-CZ4(XHOzm%O-&v<;+w*93ZMrkjKI-{WV?^w7JM^LoD3;Pobs77}mD!tWZA5mZI(OZ(`V847yJ-BW{S1un-o)UK<6-BeJ)Qt=4lBU;SGHjGPqg@I(0}u>7WupiL1QdJlqEFHk_}We6PaDR2(_wx;wR)LhjUMh4fNI#Rr4SMhKWn1y#UIeISE-lF$gUzrGg92%a@7^QZ$_vOg|HXQV|eRsKdC!grNzq>KK3@fzApU>?kn{t_y!S>WvP?{a^@Qg5Ij@dP{9F!<x6L=U$d5UMpt$<KaPj(jN}&!Egc|-0+)T7g_=dY<?g4p(ZMe_I{*%<Hew0fTMwbm<_Es3)G<~2~jw>VAgP6zVy>Gg|kPQCPDB6cOYgKt%8_bnAoTWl5xh$tDk@z2&ij6YlDrNNlJHSalv77nWWWor|BeU3uyY5x({mBv*JiK;DsCkL27enChD$r>Y->p=yfJa6KXHOj5z}bODjoeD4tQxT|>Eh6(m<SsAEu8g}7UL?fPl%gRHKv0tGoUIrGp?nu9W&pMj=vR)ArOnn_VOl17};n71=IL&55wA{5Hp3xb_DhX=|jI7~73kFaqtLCyj1iMO0VzvvKUZvk1!dg;Za6Q&_ZbT9}`!4*=52&0eY)6#Q&G$?X7sgnq-SFp{VUIVlChZLSd+K9k;R8Y?l<N#wScIQXNTYrV$L`?3rXm`wpulbS5Th&`DC^6j-0pl$SM4B0ZCbQ;<4cQ&5AW&t`L5GIxmBl`q83eD{GyhzwM1?I5y!oBKdWKheD@7@|o1!J_#lpV=mnRGARmQ33)p(Cu;sp!6$R3hN!>?wvPK|O?dP{t&3NLiyTji0nj`IF#6!g--(UB;2;yGSftOae47)|9Yh?KnwK;sAWYBS_nqgBW&Qj(-&UX_DkfUwhR1;d+z@f&;G8MP;!7j}EpdC~u-XAjzkJrERs^Qu3}r9?5jq7crQnFoSY^dmsUkk^G1tO1#&(HEXdXec~M-SRGr#8i)P<0I|!7CGHAlg37Fi()6fwy`NokYJ(c1`@Xlq+Uzg7N>C8xZJ>jyhkhJ$k$xXX!_oz2_6g>@yBYrsh(KP-TTt3r}#>>+Rb~rD!k_7B6v0R_P>Al$?fky{P_0wx4%(!USGZaU-agex4(kxZ*PC0a$<H;$I1l=b(}Z=GJeqa;v6=#$Za7A*=N=SN=g`1TmaZ4Qm_zilAv(`cJY-Dft5HeLVi+gXwv{Vp`bcqssvtuP6oRlQC(0bqb#1abVAT|OI$#K3Hsh+b~lLP6cj|_tsLMrFF<#c`M+SW_q)BpL}87C?*tfMmX}$;I64E@BYO^_Qy|{c>^U>l7jd*i%zG5s;9v0`{MppWMZXIG+Pq5#<8N~hP#7a^9kzjo+s}G-2f!LDmh!mKc+`CSc=yW(j~+B0KW<LLgW+>{&w)VhJb+s-)@+K?+O{re)W%gKEjrJrl*yFnT#_|RkbHx4!Ndrlvo`^o0))oVa5S;U!&jqD4=mzu+6Vpa^sX*(03uiu4w2}EArCY*3=3FxojPI?fSf_=1I|~@HO^7eQZATLMbpFEA)-Nb2XEtOeR>9(9%u~II@HLfhL0z!<R=vHZB-;q9tLLUkktsUY=F-<Pj%{8ygQ!WMOH|>bb9whv8-&8%x-(q9``1)BrR10s6!XSEUPH+=hx*1j)n*Q&bOS&67L5^`i6!E&ZX2^f?*T@7n(7YCa)IF$ai$1u2fXKwH<_-ua;1-U+Mw|4<5THsvkE_z!pRzeT(*7R_r@?>W7O+dNUmKblpVy7J79Vh3Fv{fMD;k{wr8#-wg_SF`R?o3HWPaZliKnKtf>K$1rZ;_j*?==4VR-a-C~l8^!_vtbnE>*G6UpD0CSNQ61~xoCtJ+H$g0gsM^Xo7Np^IVu?cNn=R2_VVy~&wlEa00#OwbV`GUlva{$;4s#Co0)frOjyPK=UqhdG=i#>{xGY)Yp?8ImGyqatK&LP`IUsWZkmhBHs~9N2rzn@sL-1qlmE*f5nDe6ZC`LsKs;N}C6s@n2wcO7-WR-EHJ1KP~m(M$^)R0ESL`{(}(g@7tL_5ByB6Rt=Y)UA`(wW5~r1t{U2hg)kBFy&?0VsuN!L7V%fsLTWzC1psPJptBoX&~Jk){OvCJ4x7qUn0UX2Ln+TF6Y!oZT-Uf}DOoy~})6tpu|HuB4wt7{YT>4Jn}TSXolZsxOwQb^%NzPX&9|#CK>NUL5b{xA$QR^n6XwJoBzx{}il9tsddt1;~LYwAm0cgkQ+iiJAyT%VvH#^Ft74oW7*lMpA@QwAu%1fYstUfGyaS$d*b}pknQadN3gk<!g(#4mU+*EY(H_g9jnrP46=PZk4e<y_-h(TJyFm5=H;`j3`Wz;<#;s2HT;Vn<B2VSja^o29pU%uTJ`rFae>!z5E)M!IlexQ<Cqj2%o&Pto!C*7RO+N@$VWAB2Im@^!?C{E~j_d$}sP5=_jBWPBqX3G;4s&b&!|Ui=o|jl2UF}G%{j5SC%bQt@x^-6kD0*EFoQnytQFK*qYF8Eu?`PVGCj4#?CFy%r7V}>-Nx+!I($ru{wc+P8Zwv<4|2w8BpYy0!+C2x?YlbG^2>f_t6?7$7aRM5!P6S6sh@axt<5-G#;HZB)iX0Cg5c8+n3%ozw5*BuK4{Bnq36ZC4UrgCVG_JSFlgbOD7I-UZ;24-`TYW<*Pya8+hA(de9@Ives-vyFa(-x0%Vjjcj3lpP&P<b59wf2mmmV4WN)AEpK1=-lc-`M;PR|E*ShYolsItI3o6*GC2d0z!#t34mj7JdE9kC3mQq93|bJ$hBEVm0O(0U;RbR8=FE-eDO|vsn6Cpee-l%=w=)G%tt-|Opko-Wx(0d&ISQtyx`!_U51g&&GO<E{`p{XS3}G-^Aut7%!8lcljPJW$_++`(6LgLN7S{q_3Y!a0RppB>l%2nwPThA8Znp8VD=z<T$0UkybtuD-K3FejsB)8MxRT~+*scj9Ou$#%QYX#bR-*y`eW&VJM?v7QNckg(j{bN!CIB?uOhBc2TEl2IbO6kifG3oXQ$Qg??`9<*>09b{qsefwSciNy>&#!I=#_d#sK4V|Y^WXA%0YoYMQHZ87i@y8cs1#;Qs^s*2Yo99FPPDqyBT(B=cWJ=!QTUsi@k0HDIX;(_fhZ;$yO8au_t}2sqYowZ~Tz}&jXm)`6NP{6YQrPM!g9AicwxaOal|YPe5rsV=7AZ!tLizRpT8hGV}~uYCG|rok4UFCH~BhlXKO$_MEt-h8RZm=c+*%XsNr~U=sMLYC!k-(~WL2?Kg>z07nS|Ca}Vw0bE$;){|9YE`YnWE9=RXNl_=uI@kAE^kA=`9ZoSwf<UN9N$M6o6BP0b07I?C60P;G<J>J2*xA`p+QB90ZRltf(0)y}xCaA0MLEu_8sdBsD<LiW!Ru&^8ykXv*(Y3R7g>C-%;D(PW+3dFT;JUR=H>wq;YHiRi?%PC>ihS1+O+-7Pw1MpU~<3e{rgPB-Z@q!C94{0QA4XIV19!y;(AHmiqL|Eb~4E^b{60(7Cl!}sA8y6dG~b_04{-O23~lYo=F{W$(EIqH2Ixe*g;Dl5n*+e!DwY9Qy@4|z$);I;FbDzkP@y^X*Rjf4U$|KTUKe9U|#Q=XffuqeJ7LWnTZBS6Spu_Ntk2>ibKF2xqD<S&;!}ad{&JO?@EzT$*JO<z;zLdD+VC|QGA(3@al@b0aOAMX~q;K`zpbFC0YXxj^NXACPMiaLm>6UOd_a&K?%_jvVBzO;to{HEn|=e$UE=f*HWWgQvc!$`SFR>C?S#1P}8<9Fq_7i%u#6OQ9ScO7{eJFU~unwZ$0fDzH9MMY1G0|7}RJ>?%_t)vj%gDA)QAxn&R_KMlBLuu!5OI+XNJIP~l^hdC@{B@p=gZTsB>$LM(~4YXoNOCF>y7_yF114Agar!8>7;D2R+p=^8X)b*$Lp*Q8Y}MDKKiglLQU*=aT!qL-VEO1hw-ixf^@bg^S3m%W@<EJOsV<BA^Fi#q2DX^KF)!)RrnqlM2rO(HL09OKi8!LZWGdM!du!Oj}n;>wc7R0BjBp`8UE_pdfJ&4NwYjMdu$MLbo-0Lg$VkMn}WvB<A?7y;Fw7}O~)*JgWaepo|&FWxzGg2fK1Z(NV^(11>qGv~rXGa5{Lc<)iHa2>j0Hxe}U3^y5swDQ8oXJl(k=mMbO4+vf3x-hZ<c)zrm3j;FPGCh>YTBD_X>;@4@8!(`H8bv|suY_Zk?a*`-T4Qt-@D>1CAA^Ss1XEH2p=+g4F6-0i3CD~qd(-Ial9dLyBw3k>O2B&!GAVRvu@<Y6B6Po|d8yVz&_b(W%-1nUT#HD8*vvXU;YBXb{J_&#fv+u$7i17uxP+C`WjT813MF_^L?e|xftG4C0dK*8uaXj|9dWp2@rL)XpIW&e)+39CXs*`D8HrbYkB|Q&5|=l_3ksPFU_!}#Sq9>(kPAS#htWX?n^-aRQ$X%jNj6^XtK^-wl-qy0{l$l$efY_T|91N?xBv3t=eNI7ZhwFKueZO0*FX92bNa4)_&a>};ivHC?>_wG_Lp$?_aFYt?XRIQuD9L(5(@wL!_N&x-D2WsOI7~u$Nz&K(`YMGsigBrmhP*H2EF`V!9URa?{0r}`;P#@uWtYO!%vmlU)=r{`uZtcfA`_P!t3ADYbf_G(CI(J$DitI3s?Hp+y8m{s}Db+W^VrxVWZW({|ongKp*~dWsLYL8zUPbjOpjM{|9RRf}`O#*d#XfYiwA}G0RBOS@~8;!DM#5L6ViZB?cE2G!0yVAR97+lX?DVVy-c|gCR)ui!az)6VxwIXQCG$E$F$_3e&K~R&@5#blx6jQH>Fq^+#Y5@J4QQG9)qfvBIE_9kXTr!kXuJiQCT6`S4=!zyc7c;1wi$@MeL5h1>%HA;^saC2+1Wa#>p5bdof?kFy1CzIJFVlhf+@p;EK|01JxB5iPG7Q2;FAT^h7Uj5or<iC~jJT@4E8men-W_Mr1(II<7><3rlMP&f@Dwkeq0|I$ReO+635oqAUqS{^Cxtu(M?p<7%~3a!{Pll3gr3dKaElOPK}8ysjc?;Vk+B~oV=M}b;c^L5_x_3LCh4b_i*%;rN{^k#K<7_EPZ7gaCyh~re{z$S}DjX~r2bFYihXZFU%NVLJ4{DaDuHjn^#9qy4Hafj3@F4b3pqefvM?W6vtQIIgS@$A|25p8+1z~`ldVT3Uf_H2XK`}ZVh)jz5h4eFzuxo_s-0nu3f*!8`9WVnU7H&V0h6e;&fVRYqPg=lAxy~6gLC5FO$a5Rv(8RCJOb6qeu{^MBiy~nJ@;M$ZZ7&%-pin^JM@cd3*?$0)<#b*EPn8oHn2WKcAcZNqjbt7Y9T=**I%Yy7tLEuiM=rV)pDFt(<cU2~r`h#xojR;`(yA?tONN)f4XK7*O>jXu%lBCyx2OTd!4{cw1{^?oTdeCT0?>_l||D=GH1C@CDYp!}h!+yO()t;z-=8lA-{aK|OHspi$)82uakttg2l0tD|f}?AoMO^t)6Z|yyh*;T5oa@a4hw+#=n1>cdwr8Gg$bp&1<0q-9j2OY>CVP4rDPmz&=?)KZGm?KA5+N99n$FKeW4MW*_K)!M7i96T*+!E9PfNU*93B|#{2LkYY^eZGO@JOLgyujkSTWO%j0UGuGX-zB1As!$(`j<g!ar1pp6C&U2wtbteY~h(W2t!4!arbdc-PaZ#_Q<#ZV&(DJ)jZtxov-zVO6H0U*G;F2MC)eeg5zdf1p7LcfSQ2@b4M<pgsCavel^CFW@U{m>I6{@@EJ%ZtbGMOIvuj_Qc7@xz(0>VZCg^Ng><Y%XTR$%QYB#Go0=OWIFD!4MyHPid`+nm>g{@m)pV9L1!@aulgpni4&hM6R~|C@@6HV*}z+1NG*-l^RvQ{$N=hDAOMb+&Xv|Mmbjq?-IeX;!$zZ_x3U+~dNm0iwO-b!NVM4K@%DXapml<zTG>cpCg2&*&$L(-J_O)$D<3$c5se6o-Rr7>t?Kg0*z!tqQNDGCpflf0GP6gmF3U~tzT=km+gyf^qD$)&LY_r6Vv|KLs!g=%P@Pq3RfPE&tH`Wq)l_Ej7vjDaah+Bzq-Sj*(|rnR=B1T@0?+)f=HA>0K0$@UY+N*rKu#GF*9e*YP5a<gPgYTRjab#bPUf+{LLs)5#B)##+CInwbLagIw>o$9eQB+gY^7}%#tqWT{63-5`^SGfy?b&`-v_vW$ew`OphlknvBfIyL1E3CI~!MS_b;s7#_pp=v$4A!?}A3k+5v-MI&EfJXxtg~k0yW8keH{pjZ48a4qYn@L#vE~9pq7#t>tm^WJ_Bf@1AU_UpUJZCmk7d6@4Ns!FDgG`!z-MEfvg(t>y9k6EUn#yYu2BRtt~Q)w&aSRwLLqSrJB;`zAQ>JTAtAj{FG&5WGSx6(zAlOH1DV{*?*R>eNeN<YnRT3GU!vexz^s#uwQ4KhYM8ZDz2vK1-Zr#Q}Eps5j~lyL@*+twS-rizh=k=U)hM@y9Aug~dq<9LxhEG7o?FsoMIpXj}k6QMWXP^!*Eyg|cY>mue`g-n!tzb$Yivk%fVOmdLyKYYI64Sj^s}KRM_Xtxjoc2lum?_IH9LLK7fi$IUSe%%c7*svAbQ8GKDAwNO8rwFKd~?xBZUFtl_Qx!0d<W8)#N=yIDKFbY&-9tG=Vn3zjvrD<1&uUk*Fccy7x8I1476w&tFR>E(N{gWGAubZmBJV;LK%5>hpe|Pgq;Ka0yhOg_S6-KC%GY843a<)qxQUW8q{hji({asI?b@ANl;;9q1d0HksJG-9ogXl0@uM)8HxO+=BecoUat>Zb{{5o4Fen_Wwoz&q0eFu+DZnHyY3Lbc)vsi2R(tQdIck#g1U^r3YH2@S|137W4kG2c3gW$2DfUgiz3J|CX_UBtx2G0d1<p|pM38mmj&@VTX#GA)-1eouTqQpyv*syOXbmV^K%+L9O0X$_K_%m@{;0PW!93>FXh9dTB^MYsTGGM`lSd>Mt=ZN0$GV3_N?W0sm6oPjsK@7OknRmQl+c^y?XaA4{`7sAJQPWTyJ#c+GCasBQP}Y-vr+omVLT3&w915n$!1O${hjbc_hQkSaukJ*vbjNwSJ#*fA+lXbPF?O=R57Y12@%m`?z22f1{J5v3ZXvo&cfDLC8hkdqFj>c*?Id&GXZdanTtL9Q0|`6MXe@$tawd*8GM|G^?c>_GTNC2M*R72)P8u8?wy@O0-r;cct=%~o4tnY|%s2ccUW&_GiAB)Tv3JBol7gF@9oDpkV`GWpw49>0zeA3(yHA0ucP^ZG2WC#7Y6nq8XE^h1>F34;vRBp!-$cCe7}`0VA|nnuXYNXZtfOT;L%;3sZ0QzFGK#C=HZZIwwRXYIq(zD8g%^Gtg~#V7)`f8Jf($G!g7ae1I8UsN2gx^98}~Zkx!5mz-(q#fbzpa#d!c;>M&kY5%~gl52fdNqI|R1}4^g31LZP(nuyd)GAVmKI2%qID@Jv6X)lYRZ9Q{epM#9FXXu2*hFU543@p^MjfFF_CZy$`sFmf#5Mjz06K2Y>FuJ4&Z&;lDsN+>q~I6R~UekfK%7^DNxSwk>izDtMxO+T^mu)W@@Z=qTvQ^rTp3O6&dV2j9M$E9rdDX3x~L{A6_nC?B)!BX}EDB~xhF_s)5O&xTu@%U_tTP}t4XIUCnD<-x1L1x-wbsA-bNtpB1Nc>(t_{<Rne!-u95*mhyZ&W-L*n)|r7MSYWR=298*WAroV;K5kjw7`wJB*+t;2lsb8FZ|Va?b$2iMnFF(pY(Y4__5dx3UlUIqjoS`}tv;4j<dNGVNJRN@bB~fSyuYSnoDxZ@@1krzI%`xSAzkSI~Zen>>QE#7*d~Ek=U6c;<i@z6WwYG49<vzr>qjXr~j<miugtp6Ta3g#~H|>;$uv;8#DEQ&%NsIYh*AH&TF-w(ev26C*{G#Dj8N$?^2i!2^qwg(IYmds2HO)PYeK$;x4yEodaAbZ0!$nBlQ>c9#wJScRzsj%Ftq<?r+IoR{!aD*gErTME|9E8&|@%@C)#A|qMF>E&f49r&_08uSkAEHMG6?=ZGR%FXP=I<G7;aY`9lcm$TIe$+VaSKU4e_fp%&I~B9HC2A{-4Pr=kh8SL`AWQqbE~qMz=R<x)vu=w_M~GATGw%Gbfz%~o1D`3w0wzd-5;)toKpcD%ntyoottw7sa7#(bdcfYxX%I48><J^JkR*YfD>jO!xsO1yKT~BK5sF3+ZMm3r)E<xbl-I-2%khgIXvQ~(2Q~*22eGFNNB!shLHoc4E3Na2VRR3SVH*>j*{{KV>y6c-wZyng(nXB&OnZS$mufmPX`=A#G4F?V?@i}`8PAtz9t+2V;>x1+0kZHl+y0Z7GW+uUshn05h2;YgiUq_cOS6&f*ZEPthe+hg!<7UAkGkbDqt|=WALEYyWCgS8F)sle7?KQhj#mVUS*}+(#U2ANA3Y8Q1FGO-ti#wtedtOVgG5tw&;W{p=^u&hM+sX}rK7DtoGwd0B$g!R@%0MZnq4#PMutc+GZ4?|ius*{F9tM=gRpoq9zh?`%(H2c3naXn9W1mN&ec}qMh?C+%ZJ**b@4MwotGG-yc*G?M~{qq2AB-?!mZ0~K!uerlsthDJDw=NMv5qjNVJn9w1%COb;^5S7h@3xL3C;JgmekdVp+;t!w<9I3H?EoKEtpRJDLJd?Jh7DE?Zyo<0&kEMltVA;?<-Vl(BbQMczr4vauj=$yGo|dQ^;g3p{%bk)NUV1hEp0X*9vOR>9UZbk)e!4*t=r!S`&w%kxykUdFT?+ERwQ(m=o_Y>%81N?gN@I80zegs{UhtKbBt&bg=b-k4e5EOP3RQd*J^|E#NQDM_AbOze#3sn_rf46SDqJMugz5=AfOVak&w%sH%-mQOf{WzR<x+Qvi>z>w@{P39qhm10v~GK(5E={_fQeEMU_oPEho3bJIHh4dWMCS_VGlE;b-hNiTV;$vl!2DMa^(y6hd@93h#;P}O|3aDWz6+9Dn@GmKQN~|6?wjVp&i<5WvcW+c9t4~{2s@#YfxvFo8b!*sxfaG~#F*VVOyTwPCEHpv$Nu(uWUJ_xsY>x<zucu=URi1}zFnl(Y66V%0eTC;+^+za+%*+oP+63Z>C4XdYccFmM(6^fP%~r?3agK?ea>_K(^;bV@e0htTrEx8nBVjWJWTdZw^o&*|>Wx+~&5S1wF!xyRO^rC_gc>EZw}X<ZsXJ&c?O=A6orSx@5^X`(dc7#-#|lMD>W;dJ;#r<VM)XDv&h)<kC)AKgw6Zk9&3`H&M}IFpj$hO!uPI<V^Y2L+XL5$eXL4C&$um{8quG`&yFVCD+6M={E+)ZMi^%~gVPN4ExycDw_OVxdkGsh@HDN~4g!0745eEt*f<RiydEPW}v%#}=8mCghOD{fu>#a}CEaz5|hZ!eFJ@J;im#dY<GaJI~=S3rA95bVs1@hEagWj8?US|T>=(Gpjez!g8+1-A=t7^64JBW_KJsKXhpJM^AIC@8D+>Q$lm}na-N$wx<zKpN92@bG&*dLGkgXhwGJb%?5b@NC#Ym8_e(QkI2QmSR#pj6{h8!F~nd~Sn@J;8|ACXc5${pjw1t%~kV03rdCW)S%6IIzJl!$@CD>8vSd0QoVl%|!_JVz6EunJ;_aj&<(FFlWO?(9{;<$B?2;7&rz0X8i47@}f8CcNoOn3(5^55}(lgrwk_H8_ASTEmAzOKlxU;i_xVe0^BA%Xd=dKuG4wpygVzv#tpN@$j9_9Ag?!?DE+}?NQqw)4Rc!u1|4{#fU+>ZZOo@&00BDg(hm)m#mK;=C7anSwkT;ZYX(nz8S9nHZ*_&1+sE3zf&VrsYdqZHx`|c}DAvV@zS6hUN{rE{q(f3}|CQFxeyM2ih-+)V{_qdD;Mwhu@$ht4o*qCO{;%sMuyz_pm%dvUB3gp0Q$p4%)8~nXh_ijyNSGrmj}%9DtO4qcbDc$=DeerC0JA9|6O4gbF*zZU+qNLPlRPL{nKF@8P<b{Q9`e`&kT#_!e*L01>an1VO1s6Pz&?!~pfq)QSI$Bx36OF$Ode&ijclMGl5E`E=3Po-Z32>Mq<S&THjkFeJUcMzUsBN;E;oDxj_KVl40O_C!<5j?2gzZv_7xCw3P-(i(0|!e3bN_nt4LrnTz{GQg{eCl^`7<LY{@f?gFLDBo8x2}R=J&TFFI=XyF3X%QLDjR8zQ|42I`Vk7G}!!ui}Lw56~>jnME5sjE%{(jMApps?6q1m^P)0vu!=Mb1e%)={st%UlXLIkm7}825OcL37m;+y=#|m0K<5ZrJkkfDrxOhmj%G6p$$zS)G=&evu8nHw4%vgnOsHNQnm;U8@E9jSQMs21SBmCJ+dhV?Y9;p04WtU9a@!^y5p?;Y?lm1wNztnv3`o$II-rYsAd#<t14|w&Wb+$I<avP(Xw_M4N#=*LHl{{5Lb_$_a@?p5Q;@>-Q7gWC%N)VW<qx6Tc;o8K)bP!NitfZ^`|+;tiY9yg~`4&N8g*x*zHWFXUAMcD@~mz@j^Ao5rlG;chw5@dzQ;he6&;*ozOTk9MU7Sz-|q72x@sG2=H0IchDW%ofqxF^J0QW*I!VIqSQJ*&l%WpNC-Q}=O=fdQMgFk6eU|k=2_Mu>j@2#EIX>&LMJ%u2os(Y(%}PF3628*X9d(&c6(DZ+)`tOaWWAl#%T{nB992js8MhHA|HFUq*|W}r6>rpjivG?Ng=StgZ9z*#gH~cq9v&6#Ux~<E%71+OSW24?5dEy3vDv-;+Q2V08>eSVm;o?x_{9hPcU@bA7Das)E(LCAI1Lj3`b%Iy(<NkSs1i-SkP*(JSLJeEV3&W2}qjEW!?b~W?o4L%rZV1;*hbye!c+4Ns5lr)_6k6CEgEKUHaex(a+BdKjuQYv*zc=D(eVDnx(oAn_uoe{%Y~nZu5cTdAnae{_3IYedRuWxVt-h{J7a@IJ3vz1NY&B=EKG8tKIoxw)^l=bMe64oqLbI`U=;yJ1?7+ov!Sdcd}k;%VRY^rLCUi$=|B8#`XXfi%SE@WYU~YR%^@8XbZhA8t86g_u+PP7xSXzCRAQc<Ws=1%^D{PIxPYQ#U3;tf7xiTwSO9})qMQmtB2xU-nf`i0z}Rj@i7Xvh=QN>M_`j?{DT{dN5g{}mq!*eT$h4?$%fUc8>*p7IT++3^6L{Lhrd-fCPTp7+AtDBW!dJ~3!Bnj+2`Qb&(EO}eFM=3Jc!3nZJen5YX$G%cg@e6S*|$YbbT_ZoSJ1UKK_itnXlz9m@Q(dXu}=!pTC%>5_zyC6^nFgm1s6;DUq(7)dmhaz~wPq0UHd+Loa9_Fy}0CtSgqrJ{sB<7MMj&?5b7$%|gzjH9z>o(tnDuf!Lv?;PyBcpTJVtX%Ua_J_9Vtt<fSgUwq29l2P;oceA946c^8IW#ux)wa?g;Q}BC$x$G>Lh-y?VMV;v#+_YZ!y)4|npIFCi&mv{{$JQ>L;9SGD_0m=ya82R!GrsA+>n&JpEEJJr-Z3K9hB2up)d@ucr(W5araX=U%CvjX8<lkdL1|Hq<HpI}!gO&9rGtk6G5(PK2nF@QwntgqYB$#*qKrZmIL)>=tpGM@1=2bLk{@-o?b9Hd;cBCevNSi<(PD#lA^@M4M<dd<L3!DD^7jHJ$56%iUXSqSq()2*wL24epkczSz;YM*9)nrZ@E{0ld<td}cykSnA3QRT^L0q4gEb^k>v(Zu;F)0CKMf=HBOV}JGJ3Y_oD5o?){Ri!43O2ZYOz^wPi2)hpr}d=orB@{)u<=qC<<IM=gZjM6G$tdWfPLhwXG^_g)WhOtZZ6{nfRbt*8F_98;V$bD?f5dD~mtUnLrbFOcq&G?Cb!Zl8Ug6{T!O|k6l!Mj)Q&?f(h0=;el{@NuMekHP}r3;eyhl_lDYSk6%0;wnyDM7l28=7<W(O&r~>gA%U3-Q<g*tEj_+WO-Ih@_fN_5Mhb3KTV%)e3dd6MOcn2gj7b!!xSA4plrt{yL(eQWgb3z3LJT`UGP1*mi--W0qDhkXBviE4XP!2p<5t)+$q=>XEM!)qz#S9ZOHm^y`43-|fGU$Z=b*jKw8}}0dl<#FX)#8w)3XRM2#Tleu6;P{7T8rH!u;i*jO@Q4qFISQ`GBxAad{BEZsIam0};i-{~K%`Jx_B52G3Dn7_8j+Ec*{XqJ)|JxB{N$W+H&LJ6`jc1+a>AP61hnJ90c1eYPFt^fdNPG4Ua3y6^GO1IxWiKlUh2yh?fQ&%9uT32H9=xnMPywn13$&_BtOQL85{$qUIXOkw--{UJ;uScIkHO&B`Ks}+%pRtM`Ikcbb}e)tF059q}1tD}Q{2iffqG<Am6#PdSjAf3rnA4Fhgh0u?fMVDkqQ9}~r(AH*5QzKley`{xqqFJZUH6*^QIG|Kg7{CaRp%RGsB8JoqemCjYAxrJEpFCKi8zN;kmQ^=9+Q74q{qfn2Gjj?@UiAOu9>gHphr?HcP3JyEWKYUmPR*tfOyHJnvk<Lq)9*gh>J26XEhjv-tWxfCwI=mBd0h;orvOoRTnkc816dAcp60Pd2tRH;0)LDDc!1i<fHhR+IAva15fxk*XJ0G0yD3QzB1@u6PUiWNVS#)%xVvneofo~%OZ0hZe;Yb{$PxJvq0uGN$TeTw^(yc&7Zq;m!rvAoQHeiP1cO^IwX5UOkWVryLaw<IiN~`BIYvI^f9G}7mWsRdj&OaJoe#*I{%^*%l;NZ5ndVxourGMzZBy#wOu)eeuOgok`#Q8YI0Xj~e}oY27ML_zo69mACT2}U2{qy8i+O;$*Tw<S?#~*t>SGf+Rt*WG#b1z&F$Y6Jdmr9$a!b@3n0vI}Zz{i^ORGw(&IX(34<1;XcA*HUzv=g0m(4}oD)v{f$w*aWUsb43VHYec!UKu_!om}%fDLOV1r$L!v);T`OUoJZas*A%{l>0wzj5Dq&}hQ{_jSw*G#q>j!ZIgq+@d-z+ZFYZXUh^AFbl=LI_eUobzhD8d}~0>E?+rD_5zUgns4+~w~&>#)IFv52E1Bsl+b?OqtUSYiY>&}?&{?`cAmnxv)vo=kM%8LU_J0u-_Z_hwM7eN3sd|=lTOhGBg;jgwif&in)&#I*D$(azXDBZImD?q+<AdnKkRg-p@p1%0H6DK`^%PCkl4UwY?B24)jNz8rWE4K*Bilk#$8A@{ivGSLeE<RfW@!l7-AtA>%>|m-r^bZi7&l&mr;BByT<lodpg~Aw%?v?sRnCF&wqFvP(v65RM7QCI=ACp`Kh*hAAce5=Kli<vQat')).decode())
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
        need(b'retailCreditedPayments=retail_report.read_projection(),' in original['report_storage.py'] and b'azManagementRetailPaid?.configure(payload.retailCreditedPayments)' in original['report_storage.py'] and b'management-retail-paid.js?v=20270102-r2' in original['index.html'] and b'azManagementRetailPaid?.period(' in original['period-view.js'],'INCOMPLETE_PRIOR_INSTALL')
        audit('INSTALLED',{})
        print('AZ_RETAIL_PAID_REPORT_R2=ALREADY_INSTALLED; REAUDIT_PASS; NO_RESTART',flush=True)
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
    backup=pathlib.Path(tempfile.mkdtemp(prefix='retail-paid-report-r2-',dir='/var/backups/az-baze'))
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
    print('AZ_RETAIL_PAID_REPORT_R2=PASS; LATEST_MONTHLY_SNAPSHOT_ONLY; NO_DUPLICATES; OTHER_REPORT_VALUES_ACL_RECEIVERS_UNCHANGED; NO_DATA_WRITES; ONLY_AZ_SERVICE_RESTARTED; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
if __name__=='__main__':main()
